# 项目背景：MeshCore

## 概述
**MeshCore** 是一个轻量级、可移植的 C++ 库，专为使用 LoRa 和其他数据包无线电构建弹性、去中心化、多跳 Mesh 网络而设计。它针对嵌入式系统（ESP32, nRF52, STM32, RP2040）进行了优化，专注于离线通信的简单性和可扩展性。

## 核心架构

### 组件 (`src/`)
*   **Mesh 协议 (`Mesh.h/cpp`)**: 实现主要的 Mesh 逻辑，包括：
    *   **泛洪路由 (Flood Routing)**: 向所有邻居广播消息（带 TTL）。
    *   **直连路由 (Direct Routing)**: 针对已知路径的源路由。
    *   **去重 (Deduplication)**: 使用 `MeshTables` 跟踪已处理的数据包哈希。
*   **调度器 (`Dispatcher.h/cpp`)**: 管理无线电接口、数据包调度、空中时间计算和信道活动检测 (CAD)。
*   **数据包结构 (`Packet.h/cpp`)**: 定义传输的二进制格式。
    *   头部：路由类型，负载类型，版本。
    *   负载：最大 184 字节。
    *   类型：文本 (Text), 请求/响应 (Req/Res), 确认 (ACK), 追踪 (Trace) 等。
*   **身份与安全 (`Identity.h/cpp`)**:
    *   **Ed25519**: 用于数字签名（验证发送者身份）。
    *   **Curve25519 (ECDH)**: 用于安全密钥交换和加密。
    *   **LocalIdentity**: 管理设备自身的私钥/公钥对。

### 硬件抽象 (`src/helpers/`)
*   **Radio**: 无线电驱动的抽象基类。
*   **RadioLib Wrappers**: `RadioLib` 库的适配器，支持多种芯片（SX1262, SX1276 等）。
*   **平台特定**: `helpers/esp32`, `helpers/nrf52` 等，处理串口接口、文件系统和硬件初始化。

## 构建系统与开发
*   **系统**: PlatformIO
*   **配置**: `platformio.ini`
    *   定义不同开发板的环境（如 `esp32_base`, `nrf52_base`）。
    *   管理库依赖（Crypto, RadioLib 等）。
    *   定义编译宏（如 `LORA_FREQ`, `RADIOLIB_EXCLUDE_...`）。
*   **关键依赖**:
    *   `RadioLib` (@ ^7.3.0)
    *   `Crypto` (rweather)
    *   `ArduinoJson` (常用于示例中)

## 目录结构
```
/
├── platformio.ini      # 项目配置和环境定义
├── src/                # MeshCore 核心库源码
│   ├── Mesh.cpp        # 协议逻辑
│   ├── Dispatcher.cpp  # 无线电调度
│   ├── Packet.cpp      # 数据结构
│   ├── Identity.cpp    # 加密与身份
│   └── helpers/        # 硬件抽象层
├── examples/           # 参考应用程序
│   ├── companion_radio # 全功能节点 (BLE/Serial + 屏幕)
│   ├── simple_repeater # 轻量级中继节点
│   └── ...
├── variants/           # 板级引脚定义
└── lib/                # 本地库
```

## 开发指南
1.  **代码风格**: 遵循现有的括号/缩进风格。Setup 之后禁止动态内存分配。
2.  **工作流**:
    *   克隆仓库。
    *   在 VS Code 中用 PlatformIO 扩展打开。
    *   选择一个示例（如 `examples/` 下）或构建库本身。
    *   **注意**: 示例通常通过复制/引用 `src` 或通过 `lib_deps` 依赖核心库。请严格检查每个示例的或根目录的 `platformio.ini`。
3.  **关键宏**:
    *   `LORA_FREQ`: 工作频率（默认 869.525 MHz）。
    *   `MESH_DEBUG`: 开启调试打印。

## 常用任务
*   **编译**: `pio run -e <environment>` (例如 `pio run -e t-beam-s3-core`)
*   **上传**: `pio run -t upload -e <environment>`
*   **监控**: `pio device monitor`

## 上下文说明
*   这是一个 **库 (Library)**，但也包含完整的应用程序示例。
*   之前的用户上下文提到了 "ESP-IDF C语言" 和 "sdkconfig"，但当前工作区是 **PlatformIO/Arduino/C++**。引用 "组件" 或 IDF 特定工具时请注意此差异，除非是在 IDF 中将 Arduino 作为组件使用（但这并非当前项目的主要结构）。
