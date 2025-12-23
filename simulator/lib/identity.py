"""
MeshCore Identity 模块
模拟 MeshCore/src/Identity.h 和 Identity.cpp 中的身份系统

原始代码中:
- Identity: 拥有 Ed25519 公钥，可验证签名
- LocalIdentity: 拥有公私钥对，可签名和计算共享密钥
- 哈希是公钥的前 PATH_HASH_SIZE 字节 (默认1字节)

本模块模拟哈希匹配行为，不实现真正的加密算法。
"""
import hashlib
import os
from dataclasses import dataclass, field
from typing import Optional, Tuple
from .config import MeshCoreConfig


# 常量定义 (对应 MeshCore.h)
PUB_KEY_SIZE = 32
PRV_KEY_SIZE = 64
SEED_SIZE = 32
SIGNATURE_SIZE = 64
PATH_HASH_SIZE = 1
MAX_ADVERT_DATA_SIZE = 32


@dataclass
class Identity:
    """
    MeshCore Identity 类模拟
    对应 MeshCore/src/Identity.h 中的 Identity 类
    
    关键属性:
        pub_key: 32字节公钥 (Ed25519)
    
    关键方法:
        copy_hash_to(): 返回哈希字节 (公钥前 PATH_HASH_SIZE 字节)
        is_hash_match(): 检查哈希是否匹配
    """
    pub_key: bytes = field(default_factory=lambda: bytes(PUB_KEY_SIZE))
    
    def __post_init__(self):
        if len(self.pub_key) != PUB_KEY_SIZE:
            raise ValueError(f"pub_key must be {PUB_KEY_SIZE} bytes, got {len(self.pub_key)}")
    
    def copy_hash_to(self) -> bytes:
        """
        复制哈希到目标
        对应 Identity::copyHashTo()
        
        原始代码 (Identity.h:19-22):
            int copyHashTo(uint8_t* dest) const { 
                memcpy(dest, pub_key, PATH_HASH_SIZE);
                return PATH_HASH_SIZE;
            }
        
        Returns:
            哈希字节 (pub_key 前 PATH_HASH_SIZE 字节)
        """
        return self.pub_key[:PATH_HASH_SIZE]
    
    def is_hash_match(self, hash_bytes: bytes) -> bool:
        """
        检查哈希是否匹配
        对应 Identity::isHashMatch()
        
        原始代码 (Identity.h:23-25):
            bool isHashMatch(const uint8_t* hash) const {
                return memcmp(hash, pub_key, PATH_HASH_SIZE) == 0;
            }
        
        Args:
            hash_bytes: 要比较的哈希字节
        
        Returns:
            是否匹配
        """
        if len(hash_bytes) < PATH_HASH_SIZE:
            return False
        return self.pub_key[:PATH_HASH_SIZE] == hash_bytes[:PATH_HASH_SIZE]
    
    def matches(self, other: 'Identity') -> bool:
        """
        检查两个 Identity 是否完全匹配
        对应 Identity::matches()
        
        Args:
            other: 另一个 Identity
        
        Returns:
            公钥是否完全相同
        """
        return self.pub_key == other.pub_key
    
    def get_hash_hex(self) -> str:
        """获取哈希的十六进制表示"""
        return self.copy_hash_to().hex().upper()
    
    def get_pub_key_hex(self) -> str:
        """获取公钥的十六进制表示"""
        return self.pub_key.hex().upper()
    
    @classmethod
    def from_hex(cls, pub_hex: str) -> 'Identity':
        """
        从十六进制字符串创建 Identity
        对应 Identity::Identity(const char* pub_hex)
        
        Args:
            pub_hex: 公钥的十六进制字符串
        
        Returns:
            新的 Identity 实例
        """
        pub_key = bytes.fromhex(pub_hex)
        if len(pub_key) != PUB_KEY_SIZE:
            raise ValueError(f"Invalid pub_key length: {len(pub_key)}, expected {PUB_KEY_SIZE}")
        return cls(pub_key=pub_key)


@dataclass
class LocalIdentity(Identity):
    """
    本地 Identity 类模拟
    对应 MeshCore/src/Identity.h 中的 LocalIdentity 类
    
    拥有公私钥对，可以:
    - 签名消息 (模拟)
    - 计算共享密钥 (模拟)
    
    关键属性:
        pub_key: 32字节公钥
        prv_key: 64字节私钥
    """
    prv_key: bytes = field(default_factory=lambda: bytes(PRV_KEY_SIZE))
    
    def __post_init__(self):
        super().__post_init__()
        if len(self.prv_key) != PRV_KEY_SIZE:
            raise ValueError(f"prv_key must be {PRV_KEY_SIZE} bytes, got {len(self.prv_key)}")
    
    @classmethod
    def generate_random(cls, seed: Optional[int] = None) -> 'LocalIdentity':
        """
        生成随机的 LocalIdentity
        对应 LocalIdentity::LocalIdentity(RNG* rng)
        
        原始代码使用 Ed25519 密钥生成:
            uint8_t seed[SEED_SIZE];
            rng->random(seed, SEED_SIZE);
            ed25519_create_keypair(pub_key, prv_key, seed);
        
        模拟实现使用随机字节。
        
        Args:
            seed: 可选的随机种子
        
        Returns:
            新生成的 LocalIdentity
        """
        import random
        
        if seed is not None:
            rng = random.Random(seed)
            # 使用 seed 生成确定性的密钥
            random_bytes = bytes([rng.randint(0, 255) for _ in range(SEED_SIZE)])
        else:
            random_bytes = os.urandom(SEED_SIZE)
        
        # 模拟密钥生成：使用 SHA256 从种子派生公钥和私钥
        # 真实的 Ed25519 会调用 ed25519_create_keypair
        h = hashlib.sha256(random_bytes).digest()
        pub_key = h  # 32字节作为公钥
        
        # 私钥为 seed + 扩展
        h2 = hashlib.sha512(random_bytes).digest()
        prv_key = h2  # 64字节作为私钥
        
        return cls(pub_key=pub_key, prv_key=prv_key)
    
    @classmethod
    def from_node_id(cls, node_id: int, seed: Optional[int] = None) -> 'LocalIdentity':
        """
        从节点 ID 生成 LocalIdentity
        用于模拟中确保同一节点 ID 生成相同的 Identity
        
        Args:
            node_id: 节点 ID
            seed: 可选的全局种子
        
        Returns:
            与节点 ID 关联的 LocalIdentity
        """
        if seed is not None:
            combined_seed = seed + node_id * 1000
        else:
            combined_seed = node_id * 12345 + 67890
        
        return cls.generate_random(combined_seed)
    
    def sign(self, message: bytes) -> bytes:
        """
        签名消息 (模拟)
        对应 LocalIdentity::sign()
        
        注意: 这是模拟实现，不是真正的 Ed25519 签名
        
        Args:
            message: 要签名的消息
        
        Returns:
            签名字节 (64字节)
        """
        # 模拟签名：使用私钥和消息的哈希
        h = hashlib.sha512(self.prv_key + message).digest()
        return h[:SIGNATURE_SIZE]
    
    def calc_shared_secret(self, other: Identity) -> bytes:
        """
        计算共享密钥 (模拟)
        对应 LocalIdentity::calcSharedSecret()
        
        原始代码使用 X25519 ECDH:
            ed25519_key_exchange(secret, other_pub_key, prv_key);
        
        模拟实现使用简单的哈希。
        
        Args:
            other: 另一方的 Identity
        
        Returns:
            共享密钥 (32字节)
        """
        # 模拟共享密钥：使用双方公钥的哈希
        combined = self.prv_key[:32] + other.pub_key
        return hashlib.sha256(combined).digest()


def verify_signature(identity: Identity, signature: bytes, message: bytes) -> bool:
    """
    验证签名 (模拟)
    对应 Identity::verify()
    
    原始代码使用 Ed25519:
        return Ed25519::verify(sig, this->pub_key, message, msg_len);
    
    注意: 这是模拟实现，仅用于测试。真实验证需要使用 LocalIdentity 签名的数据。
    
    Args:
        identity: 签名者的 Identity
        signature: 签名
        message: 原始消息
    
    Returns:
        签名是否有效 (模拟总是返回 True)
    """
    # 模拟中无法验证真实签名，始终返回 True
    return len(signature) == SIGNATURE_SIZE


# 导出便捷函数
def create_identity_from_node_id(node_id: int, global_seed: Optional[int] = None) -> LocalIdentity:
    """
    为模拟节点创建 Identity
    
    Args:
        node_id: 节点 ID
        global_seed: 全局随机种子
    
    Returns:
        节点的 LocalIdentity
    """
    return LocalIdentity.from_node_id(node_id, global_seed)
