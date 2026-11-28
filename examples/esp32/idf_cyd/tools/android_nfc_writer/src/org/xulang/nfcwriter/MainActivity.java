package org.xulang.nfcwriter;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.nfc.NdefMessage;
import android.nfc.NdefRecord;
import android.nfc.NfcAdapter;
import android.nfc.Tag;
import android.nfc.tech.Ndef;
import android.nfc.tech.NdefFormatable;
import android.os.Bundle;
import android.util.Log;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Minimal NTAG213 NDEF writer and read-back verifier driven by nfc_ndef.py over ADB. */
public final class MainActivity extends Activity implements NfcAdapter.ReaderCallback {
    private static final String TAG = "XuNfcWriter";

    private NfcAdapter adapter;
    private TextView statusView;
    private TextView detailView;
    private String mode = "read";
    private String uri = "";
    private String text = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(48, 96, 48, 48);
        root.setBackgroundColor(Color.parseColor("#0F172A"));

        TextView title = new TextView(this);
        title.setText("Xu ESP32 NTAG213 NFC Tool");
        title.setTextSize(22);
        title.setTextColor(Color.WHITE);
        root.addView(title);

        statusView = new TextView(this);
        statusView.setTextSize(18);
        statusView.setPadding(0, 32, 0, 24);
        statusView.setTextColor(Color.parseColor("#38BDF8"));
        root.addView(statusView);

        detailView = new TextView(this);
        detailView.setTextSize(14);
        detailView.setTextColor(Color.parseColor("#CBD5E1"));
        root.addView(detailView);

        setContentView(root);
        adapter = NfcAdapter.getDefaultAdapter(this);
        applyIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        applyIntent(intent);
    }

    private void applyIntent(Intent intent) {
        if (intent != null) {
            String m = intent.getStringExtra("mode");
            String u = intent.getStringExtra("uri");
            String t = intent.getStringExtra("text");
            if (u != null && !u.isEmpty()) {
                uri = u;
                mode = (m != null && !m.isEmpty()) ? m : "write";
            } else if (m != null && !m.isEmpty()) {
                mode = m;
            }
            text = (t != null) ? t : "";
        }
        if ("write".equals(mode) && !uri.isEmpty()) {
            statusView.setText("Ready to WRITE NTAG213.\nHold phone NFC antenna against the ESP32 tag.");
            detailView.setText("URI:\n" + uri + (text.isEmpty() ? "" : "\n\nText:\n" + text));
        } else {
            mode = "read";
            statusView.setText("Ready to READ NFC tag.\nHold phone NFC antenna against the tag.");
            detailView.setText("");
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (adapter == null) {
            statusView.setText("NFC adapter not present on this device.");
            Log.i(TAG, "XU_NFC_WRITE_ERR reason=no_nfc_adapter");
            return;
        }
        if (!adapter.isEnabled()) {
            statusView.setText("NFC is disabled in Android settings.");
            Log.i(TAG, "XU_NFC_WRITE_ERR reason=nfc_disabled");
            return;
        }
        int flags = NfcAdapter.FLAG_READER_NFC_A
                | NfcAdapter.FLAG_READER_NFC_B
                | NfcAdapter.FLAG_READER_NFC_F
                | NfcAdapter.FLAG_READER_NFC_V
                | NfcAdapter.FLAG_READER_NO_PLATFORM_SOUNDS;
        adapter.enableReaderMode(this, this, flags, null);
    }

    @Override
    protected void onPause() {
        super.onPause();
        if (adapter != null) {
            adapter.disableReaderMode(this);
        }
    }

    @Override
    public void onTagDiscovered(Tag tag) {
        String uid = toHex(tag.getId());
        if ("write".equals(mode) && !uri.isEmpty()) {
            handleWrite(tag, uid);
        } else {
            handleRead(tag, uid);
        }
    }

    private NdefMessage buildMessage() {
        List<NdefRecord> recs = new ArrayList<>();
        recs.add(NdefRecord.createUri(uri));
        if (!text.isEmpty()) {
            recs.add(NdefRecord.createTextRecord("en", text));
        }
        return new NdefMessage(recs.toArray(new NdefRecord[0]));
    }

    private void handleWrite(Tag tag, String uid) {
        NdefMessage msg = buildMessage();
        byte[] want = msg.toByteArray();
        Ndef ndef = Ndef.get(tag);
        if (ndef != null) {
            try {
                ndef.connect();
                if (!ndef.isWritable()) {
                    failWrite("tag_read_only uid=" + uid);
                    return;
                }
                int max = ndef.getMaxSize();
                if (want.length > max) {
                    failWrite("payload_too_large bytes=" + want.length + " max=" + max + " uid=" + uid);
                    return;
                }
                ndef.writeNdefMessage(msg);
                NdefMessage verify = ndef.getNdefMessage();
                byte[] got = (verify != null) ? verify.toByteArray() : new byte[0];
                if (!Arrays.equals(want, got)) {
                    failWrite("verify_mismatch uid=" + uid + " want=" + want.length + " got=" + got.length);
                    return;
                }
                String line = "XU_NFC_WRITE_OK uid=" + uid + " bytes=" + want.length + "/" + max + " uri=" + uri;
                Log.i(TAG, line);
                showResult(true, "Write & Verify OK (" + want.length + "/" + max + " bytes)", "UID: " + uid + "\nURI: " + uri);
            } catch (Exception e) {
                failWrite("write_exception msg=" + e.getMessage() + " uid=" + uid);
            } finally {
                try {
                    ndef.close();
                } catch (Exception ignored) {
                }
            }
            return;
        }
        NdefFormatable fmt = NdefFormatable.get(tag);
        if (fmt != null) {
            try {
                fmt.connect();
                fmt.format(msg);
                String line = "XU_NFC_WRITE_OK uid=" + uid + " bytes=" + want.length + " formatted=1 uri=" + uri;
                Log.i(TAG, line);
                showResult(true, "Format & Write OK (" + want.length + " bytes)", "UID: " + uid + "\nURI: " + uri);
            } catch (Exception e) {
                failWrite("format_exception msg=" + e.getMessage() + " uid=" + uid);
            } finally {
                try {
                    fmt.close();
                } catch (Exception ignored) {
                }
            }
            return;
        }
        failWrite("unsupported_tag uid=" + uid);
    }

    private void handleRead(Tag tag, String uid) {
        Ndef ndef = Ndef.get(tag);
        if (ndef == null) {
            String msg = "XU_NFC_READ_OK uid=" + uid + " ndef=none techs=" + Arrays.toString(tag.getTechList());
            Log.i(TAG, msg);
            showResult(false, "Tag has no NDEF tech", msg);
            return;
        }
        try {
            ndef.connect();
            NdefMessage m = ndef.getNdefMessage();
            StringBuilder sb = new StringBuilder();
            sb.append("UID: ").append(uid)
              .append("\nType: ").append(ndef.getType())
              .append("\nMaxSize: ").append(ndef.getMaxSize())
              .append("  Writable: ").append(ndef.isWritable());
            if (m != null) {
                NdefRecord[] recs = m.getRecords();
                sb.append("\nRecords: ").append(recs.length);
                for (int i = 0; i < recs.length; i++) {
                    sb.append("\n[").append(i).append("] ");
                    if (recs[i].toUri() != null) {
                        sb.append("URI=").append(recs[i].toUri());
                    } else {
                        sb.append("type=").append(new String(recs[i].getType(), StandardCharsets.US_ASCII))
                          .append(" payload=").append(toHex(recs[i].getPayload()));
                    }
                }
            } else {
                sb.append("\nNDEF message: <empty>");
            }
            String flat = sb.toString().replace('\n', ' ');
            Log.i(TAG, "XU_NFC_READ_OK " + flat);
            showResult(true, "Read NDEF OK", sb.toString());
        } catch (Exception e) {
            Log.i(TAG, "XU_NFC_READ_ERR uid=" + uid + " msg=" + e.getMessage());
            showResult(false, "Read failed: " + e.getMessage(), "UID: " + uid);
        } finally {
            try {
                ndef.close();
            } catch (Exception ignored) {
            }
        }
    }

    private void failWrite(String reason) {
        Log.i(TAG, "XU_NFC_WRITE_ERR " + reason);
        showResult(false, "Write failed", reason);
    }

    private void showResult(final boolean ok, final String headline, final String detail) {
        runOnUiThread(() -> {
            statusView.setTextColor(Color.parseColor(ok ? "#4ADE80" : "#F87171"));
            statusView.setText(headline);
            detailView.setText(detail);
        });
    }

    private static String toHex(byte[] b) {
        if (b == null) {
            return "";
        }
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte v : b) {
            sb.append(String.format("%02X", v & 0xFF));
        }
        return sb.toString();
    }
}
