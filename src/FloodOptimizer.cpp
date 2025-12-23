#include "FloodOptimizer.h"
#include <stdlib.h>
#include <algorithm>
#include <MeshCore.h> // For MESH_DEBUG_PRINTLN if needed, or Arduino.h

// Helper max/min if not available
#ifndef max
#define max(a,b) ((a)>(b)?(a):(b))
#endif
#ifndef min
#define min(a,b) ((a)<(b)?(a):(b))
#endif

namespace mesh {

FloodOptimizer::FloodOptimizer() {
    _strategy = FloodStrategy::SMART;
}

void FloodOptimizer::setConfig(const FloodOptConfig& config) {
    _config = config;
}

void FloodOptimizer::setStrategy(FloodStrategy strategy) {
    _strategy = strategy;
}

bool FloodOptimizer::shouldForward(const RoutingMetrics& metrics, float* out_prob) {
    float prob = calculateProbability(metrics);
    
    if (out_prob) {
        *out_prob = prob;
    }
    
    if (prob >= 1.0f) return true;
    if (prob <= 0.0f) return false;
    
    return randomFloat() < prob;
}

uint32_t FloodOptimizer::calculateForwardDelay(const RoutingMetrics& metrics, uint32_t base_delay) {
    if (_strategy == FloodStrategy::NONE) {
        return base_delay;
    }
    
    // SNR normalization to [0, 1]
    // snr_threshold is typically -5 or -10
    float snr_norm = (metrics.snr + 10.0f) / _config.snr_scale;
    if (snr_norm < 0.0f) snr_norm = 0.0f;
    if (snr_norm > 1.0f) snr_norm = 1.0f;
    
    // Higher SNR -> Lower delay (prioritize)
    // Factor from 1.0 down to 0.3
    float delay_factor = 1.0f - 0.7f * snr_norm;
    
    return (uint32_t)(base_delay * delay_factor);
}

float FloodOptimizer::calculateProbability(const RoutingMetrics& metrics) {
    switch (_strategy) {
        case FloodStrategy::NONE: return _noOptimization(metrics);
        case FloodStrategy::PROBABILISTIC: return _probabilistic(metrics);
        case FloodStrategy::CONGESTION: return _congestionAware(metrics);
        case FloodStrategy::SNR_WEIGHTED: return _snrWeighted(metrics);
        case FloodStrategy::SMART: return _smart(metrics);
        default: return 1.0f;
    }
}

float FloodOptimizer::_noOptimization(const RoutingMetrics& metrics) {
    return 1.0f;
}

float FloodOptimizer::_probabilistic(const RoutingMetrics& metrics) {
    return _config.base_forward_prob;
}

float FloodOptimizer::_congestionAware(const RoutingMetrics& metrics) {
    float base = _config.base_forward_prob;
    float util = metrics.channel_utilization;
    float thresh = _config.congestion_threshold;
    
    if (util <= thresh) {
        return base;
    }
    
    float congestion_factor = (util - thresh) / (1.0f - thresh);
    float prob = base * (1.0f - _config.congestion_decay * congestion_factor);
    
    return max(_config.min_forward_prob, prob);
}

float FloodOptimizer::_snrWeighted(const RoutingMetrics& metrics) {
    float base = _config.base_forward_prob;
    float snr = metrics.snr;
    float thresh = _config.snr_threshold;
    
    float snr_factor = (snr - thresh) / _config.snr_scale + 0.5f;
    if (snr_factor < 0.3f) snr_factor = 0.3f;
    if (snr_factor > 1.0f) snr_factor = 1.0f;
    
    return base * snr_factor;
}

float FloodOptimizer::_smart(const RoutingMetrics& metrics) {
    // 1. Congestion Factor
    float congestion_factor = 1.0f;
    float util = metrics.channel_utilization;
    if (util > _config.congestion_threshold) {
        float excess = (util - _config.congestion_threshold) / (1.0f - _config.congestion_threshold);
        congestion_factor = 1.0f - _config.congestion_decay * excess;
    }
    congestion_factor = max(0.2f, congestion_factor);
    
    // 2. SNR Factor
    float snr_norm = (metrics.snr + 10.0f) / _config.snr_scale;
    if (snr_norm < 0.0f) snr_norm = 0.0f;
    if (snr_norm > 1.0f) snr_norm = 1.0f;
    float snr_factor = 0.3f + 0.7f * snr_norm;
    
    // 3. Path Factor
    float path_penalty = _config.path_penalty_factor * metrics.path_len;
    if (path_penalty > _config.max_path_penalty) path_penalty = _config.max_path_penalty;
    float path_factor = 1.0f - path_penalty;
    
    // 4. Density Factor
    // Assume 8 neighbors is high density
    float density_factor = 1.0f;
    if (metrics.neighbor_count > 4) {
        float density_penalty = (metrics.neighbor_count - 4) * 0.1f;
        if (density_penalty > 0.6f) density_penalty = 0.6f;
        density_factor = 1.0f - density_penalty;
    }
    
    // Weighted combination
    float w1 = _config.weight_congestion;
    float w2 = _config.weight_snr;
    float w3 = _config.weight_path;
    float w4 = _config.weight_density;
    
    float total_weight = w1 + w2 + w3 + w4;
    
    float combined = (w1 * congestion_factor + w2 * snr_factor + 
                      w3 * path_factor + w4 * density_factor) / total_weight;
                      
    float prob = _config.base_forward_prob * combined;
    
    if (prob < _config.min_forward_prob) prob = _config.min_forward_prob;
    if (prob > 1.0f) prob = 1.0f;
    
    return prob;
}

float FloodOptimizer::randomFloat() {
    return (float)rand() / (float)RAND_MAX;
}

}
