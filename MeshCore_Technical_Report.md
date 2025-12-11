# MeshCore 专业技术架构深度分析报告

> **摘要**: 本报告基于源码对 MeshCore 系统的通信协议、路由算法及状态机逻辑进行了深度逆向分析。报告详细阐述了混合路由机制（Flood + Source Routing）的实现细节，结合 Mermaid 图表展示了数据流转过程，并对系统的性能瓶颈与安全性进行了评估。

## 1. 协议核心架构 (Protocol Architecture)

MeshCore 采用了一种轻量级、针对低带宽 LoRa/Sub-GHz 频段优化的私有网络协议。

### 1.1 物理层与链路层约束
*   **最大传输单元 (MTU)**: 255 Bytes (`MAX_TRANS_UNIT`)。
*   **有效载荷**: 最大 184 Bytes (`MAX_PACKET_PAYLOAD`)。
*   **地址空间**:
    *   **完整身份**: Ed25519 公钥 (32 Bytes)。
    *   **哈希摘要**: 完整公钥的前 8 字节 (`MAX_HASH_SIZE`)。
    *   **路由摘要**: 仅使用公钥第 1 个字节 (`PATH_HASH_SIZE = 1 Byte`)，这意味着在密集网络中存在一定的**哈希碰撞风险**（1/256 概率），但大幅节省了宝贵的空口资源。

### 1.2 数据包结构详解 (Bit-Level Breakdown)

数据包采用了极其紧凑的二进制格式。

```mermaid
packet-beta
title MeshCore Packet Structure (Header + Body)

0-1: "Route Type (2 bits)"
2-5: "Payload Type (4 bits)"
6-7: "Version (2 bits)"
8-23: "Transport Codes (Optional, 16 bits)"
24-31: "Path Length (8 bits)"
32-63: "Path Data (Variable 0-64 bytes)"
64-95: "Payload (Variable 0-184 bytes)"
```

*   **Header (1 Byte)**:
    *   `Route Type`: 决定数据包的传输策略（泛洪/直连）。
    *   `Payload Type`: 决定上层应用如何解析数据（文本/控制/ACK）。
*   **Path (Variable)**:
    *   在 **Flood** 模式下：作为一个**堆栈 (Stack)**，记录沿途经过的中继器 ID（1字节摘要）。
    *   在 **Direct** 模式下：作为一个**队列 (Queue)**，存储预先计算好的完整路径，每经过一跳弹出一个字节。

---

## 2. 深入路由机制 (Routing Mechanism Deep Dive)

系统没有维护全局路由表，而是采用 **"泛洪发现，源路由回传"** 的策略。

### 2.1 泛洪路由 (Flood Routing) - 发现与广播
当节点不知道目标路径，或需要广播信息（如 Advertisement）时使用。

```mermaid
sequenceDiagram
    participant Source as "Initiate (A)"
    participant R1 as "Repeater 1 (0xA1)"
    participant R2 as "Repeater 2 (0xB2)"
    participant Dest as "Destination (C)"

    Note over Source: Create Packet (Flood)<br/>Path=[]
    Source->>R1: Broadcast
    Note right of R1: Check Deduplication Table<br/>Append Self ID (0xA1)
    R1->>R2: Forward (Path=[0xA1])
    Note right of R2: Check Deduplication Table<br/>Append Self ID (0xB2)
    R2->>Dest: Forward (Path=[0xA1, 0xB2])
    Note over Dest: Receive Packet<br/>Extract Path: [A->R1->R2->C]<br/>Store Reverse Path for Reply
```

*   **防环路机制**: 依赖 `MeshTables` 中的哈希记录。每个节点维护一个 `Circular Buffer`（默认 128 个槽位），记录最近转发过的数据包 Hash。重复包会被立即丢弃 (`ACTION_RELEASE`)。
*   **路径记录**: 每个转发节点将自己的 1字节 Hash 追加到 `path` 末尾。这是以增加 Packet 大小为代价，换取零状态路由能力。

### 2.2 直接路由 (Direct Routing) - 精确传输
当节点已知路径（通常是从收到的 Flood 包中反转得到）时使用。

```mermaid
graph LR
    subgraph Packet State Change
    P1["Packet at Source<br/>Path: [R1, R2, Dest]"] -->|Send| N1((Source))
    N1 -->|Radio| N2((R1))
    N2 -->|Processing| P2["Packet at R1<br/>Path: [R2, Dest]"]
    P2 -->|Forward| N3((R2))
    N3 -->|Processing| P3["Packet at R2<br/>Path: [Dest]"]
    P3 -->|Forward| N4((Dest))
    N4 -->|Processing| P4["Packet at Dest<br/>Path: [] (Arrived)"]
    end
```

*   **剥洋葱机制 (`removeSelfFromPath`)**:
    *   每个中继节点收到 Direct 包时，检查 `path` 的下一个字节是否匹配自己的 ID 摘要。
    *   **关键逻辑**: `pkt->path_len -= 1` 并左移数据。
    *   **效率**: 处理极快，不需要查表路由，只需要简单的字节匹配。
*   **Zero-Hop**: 特殊的 Direct 包，`path_len = 0`。通常用于邻居直接握手或控制命令。代码中防止了 Zero-Hop 包被转发。

---

## 3. 状态机与处理逻辑 (Processing Logic)

数据包接收后的处理流程 (`onRecvPacket`) 是一个典型的分发器模式。

```mermaid
flowchart TD
    Start[Radio Recv Packet] --> CheckVer{"Ver > 1?"}
    CheckVer -- Yes --> Drop["Drop (Unsupported)"]
    CheckVer -- No --> CheckType{"Route Type?"}

    CheckType -- Direct --> DirLogic[Direct Logic]
    CheckType -- Flood --> FloodLogic[Flood Logic]

    subgraph Direct Logic
        DirLogic --> PathCheck{"Path Len >= 1?"}
        PathCheck -- Yes --> MyHop{"Next Hop == Me?"}
        MyHop -- No --> Drop
        MyHop -- Yes --> FwdCheck{"Allow Fwd?"}
        FwdCheck -- Yes --> Dedup1{"Seen Before?"}
        Dedup1 -- No --> RemoveSelf[Strip Self ID from Path]
        RemoveSelf --> ReTx[Queue for Retransmit (High Prio)]
        Dedup1 -- Yes --> Drop
        
        %% Zero Hop / Arrived Logic
        PathCheck -- No --> Handlers
    end

    subgraph Flood Logic
        FloodLogic --> Dedup2{"Seen Before?"}
        Dedup2 -- Yes --> Drop
        Dedup2 -- No --> Filter{"Filter Valid?"}
        Filter -- Fail --> Drop
        Filter -- Pass --> Handlers[Payload Handlers]
        Handlers --> AppLogic[Process App Data]
        Handlers --> ReFwd[Append Self ID -> Re-Flood]
    end
    
    Handlers --> SwitchType{Payload Type}
    SwitchType -- ACK --> HandleAck
    SwitchType -- TXT/REQ --> Decrypt["ECDH Decrypt + MAC Check"]
    Decrypt -- Success --> OnData["Callback: onPeerDataRecv"]
    Decrypt -- Fail --> Drop
```

---

## 4. 关键性能与瓶颈分析

### 4.1 哈希碰撞风险
*   **现象**: 路径哈希仅 1 字节 (256 种可能性)。
*   **风险**: 在特定的密集网络拓扑中，如果有两个邻居节点哈希相同（例如 `0xA1` 和 `0xA1`），Direct 路由可能会错误地被错误的节点“截获”并处理（剥离路径），导致数据包去往错误的方向或在下一跳丢失。
*   **缓解**: 依赖空间分布不均匀，概率较低。但这是一个设计上的妥协。

### 4.2 广播风暴 (Broadcast Storm)
*   **机制**: `CommonCLI` 中严格限制 `flood.advert.interval` 最小为 3 小时，远大于本地广播的 2 分钟。
*   **原因**: Flood 包会触发全网所有节点转发。如果 N 个节点同时频繁广播，数据包量是 O(N^2) 级别的增长，会导致严重的信道阻塞 (Channel Saturation)。
*   **代码保护**: `getRetransmitDelay` 引入了随机抖动 (Random Jitter)，基于 airtime 计算，防止同步发送导致的物理层碰撞。

### 4.3 安全性设计 (Security)
*   **混合加密**: 使用 `Ed25519` (签名) + `Curve25519` (密钥交换) + 对称加密 (Payload)。
*   **前向安全 (Partial)**: 每次会话可能协商新的 Ephemeral Key (具体取决于 `PAYLOAD_TYPE_ANON_REQ` 等实现)，但静态邻居通信似乎复用了长期共享密钥。
*   **重放攻击**: 完全依赖 `MeshTables` 的短期缓存。如果攻击者在缓存过期（例如 128 个包之后）重放旧包，系统可能会再次处理。

## 5. 总结

MeshCore 是一个**高度优化、去中心化**的 Mesh 系统。它放弃了复杂的路由表维护，转而在数据包头中携带状态 (Source Routing)。

**优点**:
*   节点无状态（内存占用极低）。
*   抗毁性强（随时可以通过 Flood 发现新路径）。
*   协议开销小（1字节哈希）。

**缺点**:
*    Flood 广播开销大，网络规模受限。
*    长路径下 Packet Header 膨胀，有效载荷减少。
*    存在微小的哈希碰撞概率。
