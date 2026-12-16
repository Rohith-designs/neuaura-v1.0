idf_component_register(
    SRCS
        "main.cpp"
        "../audio/i2s_dual_mems.cpp"
        "../connectivity/ws_client.cpp"
        "../controls/button_handler.cpp"
        "../notifications/feedback_io.cpp"
    INCLUDE_DIRS
        "."
        "../configuration"
        "../audio"
        "../connectivity"
        "../controls"
        "../notifications"
    REQUIRES driver esp_wifi esp_websocket_client nvs_flash esp_http_client esp_timer
)
