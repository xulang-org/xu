idf_component_register(
    SRCS
        "main.c"
        "bsp_i2c.c"
        "bsp_battery.c"
        "bsp_audio.c"
        "bsp_lcd.c"
        "bsp_button.c"
        "bsp_storage.c"
        "radio_wifi.c"
        "hid_abs.c"
        "radio_ble.c"
        "qr_gen.c"
        "usb_cli.c"
        "xu_host.c"
    INCLUDE_DIRS "."
    REQUIRES
        nvs_flash
        esp_event
        esp_netif
        esp_wifi
        bt
        esp_hid
        esp_lcd
        esp_driver_spi
        esp_driver_gpio
        esp_driver_ledc
        esp_adc
        esp_driver_i2c
        esp_driver_i2s
        esp_driver_usb_serial_jtag
        spiffs
        esp_timer
)

set(XU_TARGET_TRIPLE "riscv32imac-none")
set(XU_TARGET_FLAGS "--allow-int64-pairs")

set(XU_BIN "${CMAKE_CURRENT_LIST_DIR}/../../../../bin/xu" CACHE FILEPATH "Xu compiler")
get_filename_component(XU_REPO "${CMAKE_CURRENT_LIST_DIR}/../../../.." ABSOLUTE)
file(GLOB XU_APP_SRCS CONFIGURE_DEPENDS "${CMAKE_CURRENT_LIST_DIR}/../xu/*.xu")
set(XU_STAGE "${CMAKE_CURRENT_BINARY_DIR}/xu_src")
set(XU_STAGED "")
foreach(src ${XU_APP_SRCS})
    get_filename_component(name "${src}" NAME)
    list(APPEND XU_STAGED "${XU_STAGE}/${name}")
endforeach()
set(XU_OBJ "${CMAKE_CURRENT_BINARY_DIR}/xu_app.o")
add_custom_command(
    OUTPUT "${XU_OBJ}"
    COMMAND "${CMAKE_COMMAND}" -E rm -rf "${XU_STAGE}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${XU_STAGE}"
    COMMAND "${CMAKE_COMMAND}" -E copy ${XU_APP_SRCS} "${XU_STAGE}"
    COMMAND "${XU_BIN}" build --target ${XU_TARGET_TRIPLE} ${XU_TARGET_FLAGS} --emit-obj -o "${XU_OBJ}" ${XU_STAGED}
    WORKING_DIRECTORY "${XU_REPO}"
    DEPENDS ${XU_APP_SRCS} "${XU_BIN}"
    COMMENT "Compiling Xu OS sources to ${XU_OBJ} (${XU_TARGET_TRIPLE})"
    VERBATIM)
set_source_files_properties("${XU_OBJ}" PROPERTIES EXTERNAL_OBJECT TRUE GENERATED TRUE)
target_sources(${COMPONENT_LIB} PRIVATE "${XU_OBJ}")
