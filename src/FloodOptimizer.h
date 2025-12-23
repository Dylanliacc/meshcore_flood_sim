#pragma once

#include <stdint.h>
#include <stddef.h>

namespace mesh {

struct RoutingMetrics {
    float channel_utilization; // 0.0 - 1.0
    float snr;                 // dB
    int path_len;
    int hop_limit;
    int neighbor_count;
};

struct FloodOptConfig {
    float base_forward_prob = 0.8f;
    float min_forward_prob = 0.3f;
    
    float congestion_threshold = 0.5f;
    float congestion_decay = 0.5f;
    
    float snr_threshold = -5.0f;
    float snr_scale = 20.0f;
    
    float path_penalty_factor = 0.1f;
    float max_path_penalty = 0.5f;
    
    // Weights for SMART strategy
    float weight_congestion = 0.35f;
    float weight_snr = 0.35f;
    float weight_path = 0.30f;
    float weight_density = 0.40f;
};

enum class FloodStrategy {
    NONE,
    PROBABILISTIC,
    CONGESTION,
    SNR_WEIGHTED,
    SMART
};

class FloodOptimizer {
public:
    FloodOptimizer();
    
    void setConfig(const FloodOptConfig& config);
    void setStrategy(FloodStrategy strategy);
    
    /**
     * @brief Decide if a packet should be forwarded based on metrics
     * @param metrics Current routing metrics
     * @param out_prob [out] Calculated probability (for logging)
     * @return true if should forward, false if suppressed
     */
    bool shouldForward(const RoutingMetrics& metrics, float* out_prob = nullptr);
    
    /**
     * @brief Calculate forward delay adjustment based on SNR
     * @param metrics Current metrics (uses SNR)
     * @param base_delay Original random delay
     * @return Adjusted delay in ms
     */
    uint32_t calculateForwardDelay(const RoutingMetrics& metrics, uint32_t base_delay);

private:
    FloodOptConfig _config;
    FloodStrategy _strategy;
    
    float calculateProbability(const RoutingMetrics& metrics);
    
    // Strategy implementations
    float _noOptimization(const RoutingMetrics& metrics);
    float _probabilistic(const RoutingMetrics& metrics);
    float _congestionAware(const RoutingMetrics& metrics);
    float _snrWeighted(const RoutingMetrics& metrics);
    float _smart(const RoutingMetrics& metrics);
    
    // Helper to get random float 0.0-1.0
    float randomFloat();
};

}
