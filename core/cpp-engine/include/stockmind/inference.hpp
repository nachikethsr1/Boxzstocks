#pragma once

// Common inference interface for the C++ engine.
//
// The engine never calls a model directly; it asks an IPredictionProvider.
// Two providers are relevant to the initial build:
//   * JsonPredictionProvider — reads a predictions bundle (v1) produced by
//     the Python inference layer (PyTorch or ONNX Runtime). This is the
//     shipped integration path and works with a stock toolchain.
//   * NullPredictionProvider — technicals-only operation (no model loaded).
//
// An ONNX Runtime C++ provider can be compiled in behind
// STOCKMIND_WITH_ONNXRUNTIME (CMake option) where the ONNX Runtime SDK is
// available; it implements this same interface over a StockMind ONNX graph
// exported by intelligence/inference/export_onnx.py. LibTorch is not forced
// into the initial build (ABI/toolchain coupling); the JSON-bundle boundary
// keeps the engine backend-agnostic while ONNX-in-process is evaluated.
// See docs/ARCHITECTURE.md ("Inference integration").

#include <map>
#include <optional>
#include <string>

#include "stockmind/types.hpp"

namespace stockmind {

class IPredictionProvider {
public:
    virtual ~IPredictionProvider() = default;
    virtual std::optional<Prediction> predictionFor(const std::string& symbol) const = 0;
    virtual const std::vector<Prediction>& allPredictions() const = 0;
    virtual std::string providerName() const = 0;
    // Model metadata for reporting (0 / "" when the provider has no model).
    virtual std::int64_t modelParameters() const { return 0; }
    virtual std::string modelName() const { return ""; }
};

class NullPredictionProvider final : public IPredictionProvider {
public:
    std::optional<Prediction> predictionFor(const std::string& /*symbol*/) const override {
        return std::nullopt;
    }
    const std::vector<Prediction>& allPredictions() const override { return empty_; }
    std::string providerName() const override { return "none (technicals only)"; }

private:
    std::vector<Prediction> empty_;
};

class JsonPredictionProvider final : public IPredictionProvider {
public:
    // Parse a predictions bundle v1 document. Returns nullopt + error on failure.
    static std::optional<JsonPredictionProvider> fromJsonText(const std::string& text,
                                                              std::string* error = nullptr);

    std::optional<Prediction> predictionFor(const std::string& symbol) const override;
    const std::vector<Prediction>& allPredictions() const override { return predictions_; }
    std::string providerName() const override { return "json-bundle (python-inference)"; }

    std::string modelName() const override { return modelName_; }
    std::int64_t modelParameters() const override { return modelParameters_; }

private:
    std::vector<Prediction> predictions_;
    std::map<std::string, std::size_t> indexBySymbol_;
    std::string modelName_;
    std::int64_t modelParameters_ = 0;
};

}  // namespace stockmind
