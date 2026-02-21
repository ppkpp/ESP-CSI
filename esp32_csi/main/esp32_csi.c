#include <stdio.h>
#include <string.h>
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/event_groups.h"
#include "esp_websocket_client.h"
#include "driver/gpio.h"
#include "driver/ledc.h" // for buzzer PWM if needed

static const char *TAG = "CSI_WS";

/* --- CONFIGURATION --- */
#define WIFI_SSID "PPK"
#define WIFI_PASS "ppk12345"
#define WS_URI "ws://192.168.100.10:3001" // Update to your PC IP

#define CSI_QUEUE_SIZE 20
#define MAX_CSI_LEN 384

// Pins for LEDs and buzzer
#define RED_LED_PIN 25
#define GREEN_LED_PIN 26
#define BUZZER_PIN 27
/* --------------------- */

static EventGroupHandle_t s_wifi_event_group;
static const int WIFI_CONNECTED_BIT = BIT0;

typedef struct
{
    int rssi;
    uint8_t csi[MAX_CSI_LEN];
    int len;
} csi_packet_t;

static QueueHandle_t csi_queue;
static esp_websocket_client_handle_t ws_client;

/* --- LED & Buzzer Helper Functions --- */
void blink_green_led_once()
{
    gpio_set_level(GREEN_LED_PIN, 1);
    vTaskDelay(pdMS_TO_TICKS(50)); // 50ms ON
    gpio_set_level(GREEN_LED_PIN, 0);
}

void blink_red_led_once()
{
    gpio_set_level(RED_LED_PIN, 1);
    vTaskDelay(pdMS_TO_TICKS(100)); // 100ms ON
    gpio_set_level(RED_LED_PIN, 0);
}

void init_leds_and_buzzer()
{
    gpio_reset_pin(RED_LED_PIN);
    gpio_set_direction(RED_LED_PIN, GPIO_MODE_OUTPUT);
    gpio_reset_pin(GREEN_LED_PIN);
    gpio_set_direction(GREEN_LED_PIN, GPIO_MODE_OUTPUT);
    gpio_reset_pin(BUZZER_PIN);
    gpio_set_direction(BUZZER_PIN, GPIO_MODE_OUTPUT);

    gpio_set_level(RED_LED_PIN, 0);
    gpio_set_level(GREEN_LED_PIN, 0);
    gpio_set_level(BUZZER_PIN, 0);
}

void red_led_blink_task(void *pvParameters)
{
    while (1)
    {
        // Only blink if WiFi not connected
        if (!(xEventGroupGetBits(s_wifi_event_group) & WIFI_CONNECTED_BIT))
        {
            gpio_set_level(RED_LED_PIN, 1);
            vTaskDelay(pdMS_TO_TICKS(500));
            gpio_set_level(RED_LED_PIN, 0);
            vTaskDelay(pdMS_TO_TICKS(500));
        }
        else
        {
            vTaskDelay(pdMS_TO_TICKS(200));
        }
    }
}

void wifi_connected_buzzer()
{
    // Turn off red, turn on green
    gpio_set_level(RED_LED_PIN, 0);
    gpio_set_level(GREEN_LED_PIN, 1);

    // Beep buzzer 3 times
    for (int i = 0; i < 3; i++)
    {
        gpio_set_level(BUZZER_PIN, 1);
        vTaskDelay(pdMS_TO_TICKS(200));
        gpio_set_level(BUZZER_PIN, 0);
        vTaskDelay(pdMS_TO_TICKS(200));
    }
}

/* CSI callback: Triggered by WiFi hardware */
static void wifi_csi_rx_cb(void *ctx, wifi_csi_info_t *data)
{
    if (!data)
        return;

    csi_packet_t pkt;
    pkt.rssi = data->rx_ctrl.rssi;
    pkt.len = (data->len > MAX_CSI_LEN) ? MAX_CSI_LEN : data->len;
    memcpy(pkt.csi, data->buf, pkt.len);

    xQueueSend(csi_queue, &pkt, 0);
}

/* WiFi & IP Event Handler */
static void event_handler(void *arg, esp_event_base_t event_base,
                          int32_t event_id, void *event_data)
{
    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START)
    {
        esp_wifi_connect();
    }
    else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED)
    {
        esp_wifi_connect();
        xEventGroupClearBits(s_wifi_event_group, WIFI_CONNECTED_BIT);
        ESP_LOGW(TAG, "WiFi Disconnected. Retrying...");
    }
    else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP)
    {
        ip_event_got_ip_t *event = (ip_event_got_ip_t *)event_data;
        ESP_LOGI(TAG, "Got IP: " IPSTR, IP2STR(&event->ip_info.ip));
        xEventGroupSetBits(s_wifi_event_group, WIFI_CONNECTED_BIT);

        // Indicate connection
        wifi_connected_buzzer();
    }
}

/* WebSocket Task */
void websocket_task(void *pvParameters)
{
    xEventGroupWaitBits(s_wifi_event_group, WIFI_CONNECTED_BIT, pdFALSE, pdTRUE, portMAX_DELAY);

    ESP_LOGI(TAG, "WiFi Ready. Connecting to WebSocket: %s", WS_URI);
    esp_websocket_client_start(ws_client);

    csi_packet_t pkt;
    char *msg = malloc(4096);

    while (1)
    {
        if (xQueueReceive(csi_queue, &pkt, portMAX_DELAY))
        {
            if (esp_websocket_client_is_connected(ws_client))
            {
                int offset = sprintf(msg, "{\"rssi\":%d,\"csi\":[", pkt.rssi);
                for (int i = 0; i < pkt.len; i++)
                {
                    offset += sprintf(msg + offset, "%d%s", pkt.csi[i], (i == pkt.len - 1) ? "" : ",");
                }
                sprintf(msg + offset, "]}");

                esp_websocket_client_send_text(ws_client, msg, strlen(msg), pdMS_TO_TICKS(100));
                blink_green_led_once();
            }
            else
            {
                // Blink red LED if WS disconnected
                blink_red_led_once();
            }
            vTaskDelay(pdMS_TO_TICKS(50));
        }
    }
    free(msg);
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    s_wifi_event_group = xEventGroupCreate();

    // Init LEDs & buzzer
    init_leds_and_buzzer();
    xTaskCreate(red_led_blink_task, "red_blink_task", 2048, NULL, 1, NULL);

    // WiFi Setup
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));

    esp_event_handler_instance_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &event_handler, NULL, NULL);
    esp_event_handler_instance_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &event_handler, NULL, NULL);

    wifi_config_t wifi_config = {
        .sta = {.ssid = WIFI_SSID, .password = WIFI_PASS},
    };
    esp_wifi_set_mode(WIFI_MODE_STA);
    esp_wifi_set_config(WIFI_IF_STA, &wifi_config);
    esp_wifi_start();

    // CSI Config
    wifi_csi_config_t csi_config = {
        .lltf_en = true,
        .htltf_en = true,
        .stbc_htltf2_en = true,
        .ltf_merge_en = true,
        .channel_filter_en = true,
    };
    esp_wifi_set_csi_rx_cb(&wifi_csi_rx_cb, NULL);
    esp_wifi_set_csi_config(&csi_config);
    esp_wifi_set_csi(true);

    // Queue & Task
    csi_queue = xQueueCreate(CSI_QUEUE_SIZE, sizeof(csi_packet_t));

    esp_websocket_client_config_t websocket_cfg = {.uri = WS_URI};
    ws_client = esp_websocket_client_init(&websocket_cfg);

    xTaskCreate(websocket_task, "ws_task", 10240, NULL, 5, NULL);
}