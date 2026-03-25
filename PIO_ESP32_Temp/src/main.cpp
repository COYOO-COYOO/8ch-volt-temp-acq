#include <Arduino.h>
#include <Arduino.h>
#include "ModbusClientRTU.h"

// 硬件串口引脚定义 (根据你的ESP32接线进行修改)
#define RX_PIN      16  // 接 RS485 模块的 RO (Receive Out)
#define TX_PIN      17  // 接 RS485 模块的 DI (Data In)
#define REDE_PIN    -1   // 接 RS485 模块的 RE/DE (收发控制脚)。如果是自动收发的 TTL 模块，设为 -1 即可

// 实例化 Modbus RTU 客户端 (RE/DE 控制脚)
ModbusClientRTU MB(REDE_PIN);

// 成功接收到数据的回调函数
void handleData(ModbusMessage response, uint32_t token) {
    // 确认这是针对 0x04 功能码（读输入寄存器）的响应
    if (response.getFunctionCode() == 0x04) {
        uint8_t byteCount;
        response.get(2, byteCount); // 响应帧的第3个字节代表有效数据字节数
        
        Serial.println("\n--- 获取到 8 路温度数据 ---");
        for (int i = 0; i < 8; i++) {
        uint16_t rawTemp;
        // 数据区从索引 3 开始，每个寄存器占 2 个字节
        response.get(3 + (i * 2), rawTemp);
        
        // 检查传感器是否未接入或发生故障 (协议规定输出固定值 0xF800)
        if (rawTemp == 0xF800) {
            Serial.printf("ch %d: no sensor\n", i + 1);
        } else {
            // 数据解析：转为有符号16位整型（处理负温补码），再除以 10.0
            int16_t signedTemp = (int16_t)rawTemp;
            float temperature = signedTemp / 10.0;
            Serial.printf("ch %d: %.1f °C\n", i + 1, temperature);
        }
        }
        Serial.println("---------------------------");
    }
}

// 通信发生错误的回调函数
void handleError(Error error, uint32_t token) {
    ModbusError me(error);
    Serial.printf("通信错误! Token: %d, 错误详情: %s\n", token, (const char *)me);
}

void setup() {
    // 初始化调试串口
    Serial.begin(115200);
    while (!Serial) {}
    
    // 初始化 Modbus 硬件串口 (Serial2) - 波特率 9600, 8N1
    Serial2.begin(9600, SERIAL_8N1, RX_PIN, TX_PIN);
    
    // 注册 eModbus 的回调函数
    MB.onDataHandler(&handleData);
    MB.onErrorHandler(&handleError);
    
    // 设置通信超时时间 (毫秒)
    MB.setTimeout(1000);
    
    // 启动 Modbus 客户端 (使用已初始化的 Serial2)
    MB.begin(Serial2);
    Serial.println("Modbus RTU 客户端已启动，正在尝试连接测温模块...");
}

void loop() {
    static uint32_t lastRequest = 0;
    
    // 每隔 2 秒请求一次数据
    if (millis() - lastRequest > 2000) {
      // 请求参数: Token(自定义), 设备地址(0x01), 功能码(0x04), 起始地址(0x0000), 读取数量(8个字)
      Error err = MB.addRequest(1234, 1, READ_INPUT_REGISTER, 0x0000, 8);
      
      if (err != SUCCESS) {
        ModbusError me(err);
        Serial.printf("无法将请求加入队列: %s\n", (const char *)me);
      }
      lastRequest = millis();
    }
    
    delay(10); // 维持一个小延时，避免跑满 CPU
}
