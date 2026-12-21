// Shared raster gradients. The cache is an ordinary immutable bitmap; drawing
// never regenerates stops or reruns this loop. Coordinates use logical units.
struct XuUiGradientStop {
  double offset, components[4];
};
struct XuUiGradientSpec {
  unsigned width, height, kind, spread, count, xdf_len;
  double lw, lh, x0, y0, dx, dy, denom, radius;
  XuUiGradientStop stops[32];
};

static int gradient_parse_header(const void *data, unsigned len, const char *magic, bool allow_xdf,
                                 uint64_t *out_id, unsigned *out_canvas, unsigned *out_generation,
                                 XuUiGradientSpec *spec) {
  if(!data || len<136) return 0;
  auto *p=(const unsigned char *)data;
  if(memcmp(p,magic,4) || xdf_u32(p+4)!=1) return 0;
  uint64_t id=(uint64_t)xdf_u32(p+8)|((uint64_t)xdf_u32(p+12)<<32);
  unsigned canvas=xdf_u32(p+16),generation=xdf_u32(p+20),width=xdf_u32(p+24),height=xdf_u32(p+28),bytes=0;
  double lw=xdf_f64(p+32),lh=xdf_f64(p+40);
  unsigned kind=xdf_u32(p+48),spread=xdf_u32(p+52),count=xdf_u32(p+56),extra=xdf_u32(p+60);
  if(kind>1 || spread>2 || count<2 || count>32) return 0;
  unsigned header_len=104+count*16;
  if(!allow_xdf) {
    if(extra!=0 || len!=header_len) return 0;
  } else {
    if(extra<32 || len<header_len || extra!=len-header_len) return 0;
  }
  if(!isfinite(lw) || !isfinite(lh) || lw<=0 || lh<=0 || lw>1e9 || lh>1e9 ||
     !image_size(width,height,width*4u,width*height*4u,&bytes) ||
     !xdf_inverse_bounded(width/lw,0,0,height/lh,1e9) || width/lw>1e9 || height/lh>1e9) return 0;
  double geometry[5];
  for(unsigned i=0;i<5;++i) { geometry[i]=xdf_f64(p+64+i*8); if(!isfinite(geometry[i]) || fabs(geometry[i])>1e9) return 0; }
  double x0=geometry[0],y0=geometry[1],dx=geometry[2]-x0,dy=geometry[3]-y0,radius=geometry[4],denom=dx*dx+dy*dy;
  if(kind==0 ? (denom<1e-12 || radius!=0) : (geometry[2]!=0 || geometry[3]!=0 || radius<1e-6)) return 0;
  for(unsigned i=0;i<count;++i) {
    auto *s=p+104+i*16; double offset=xdf_f64(s);unsigned rgba=xdf_u32(s+8),alpha=rgba&255;
    if(xdf_u32(s+12) || !isfinite(offset) || offset<0 || offset>1 || (i && offset<=spec->stops[i-1].offset)) return 0;
    spec->stops[i].offset=offset;
    // Interpolate premultiplied encoded sRGB components, then quantize once.
    // Transparent endpoints cannot leak their invisible RGB into the gradient.
    spec->stops[i].components[0]=((rgba>>8)&255)*alpha/255.;
    spec->stops[i].components[1]=((rgba>>16)&255)*alpha/255.;
    spec->stops[i].components[2]=((rgba>>24)&255)*alpha/255.;spec->stops[i].components[3]=alpha;
  }
  if(spec->stops[0].offset!=0 || spec->stops[count-1].offset!=1) return 0;
  *out_id=id; *out_canvas=canvas; *out_generation=generation;
  spec->width=width; spec->height=height; spec->kind=kind; spec->spread=spread; spec->count=count; spec->xdf_len=extra;
  spec->lw=lw; spec->lh=lh; spec->x0=x0; spec->y0=y0; spec->dx=dx; spec->dy=dy; spec->denom=denom; spec->radius=radius;
  return 1;
}

static inline void gradient_eval_pixel(const XuUiGradientSpec &spec, unsigned x, unsigned y, unsigned char out[4]) {
  double px=(x+.5)*(spec.lw/spec.width)-spec.x0,py=(y+.5)*(spec.lh/spec.height)-spec.y0;
  double t=spec.kind==0 ? (px*spec.dx+py*spec.dy)/spec.denom : hypot(px,py)/spec.radius;
  if(spec.spread==0) t=fmax(0,fmin(1,t));
  else {double period=spec.spread==1 ? 1. : 2.;t=fmod(t,period);if(t<0)t+=period;if(t>1)t=2-t;}
  unsigned lo=0,hi=spec.count-1;
  while(hi-lo>1) {unsigned mid=(lo+hi)/2;if(t<spec.stops[mid].offset)hi=mid;else lo=mid;}
  double ratio=(t-spec.stops[lo].offset)/(spec.stops[hi].offset-spec.stops[lo].offset);
  for(unsigned c=0;c<4;++c) out[c]=(unsigned char)floor(spec.stops[lo].components[c]*(1-ratio)+spec.stops[hi].components[c]*ratio+.5);
}

static int gradient_upload(const void *data,unsigned len) {
  uint64_t id=0; unsigned canvas=0, generation=0; XuUiGradientSpec spec={};
  if(!gradient_parse_header(data,len,"XUG1",false,&id,&canvas,&generation,&spec)) return 0;
  if(!image_begin_upload(id,canvas,generation)) return 0;
  auto *bitmap=image_allocate(id,spec.width,spec.height);
  if(bitmap) for(unsigned y=0;y<spec.height;++y) for(unsigned x=0;x<spec.width;++x) {
    gradient_eval_pixel(spec,x,y,bitmap->pixels+((size_t)y*spec.width+x)*4);
  }
  return image_finish_upload(id,bitmap);
}
