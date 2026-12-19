#include <godot_cpp/classes/ref_counted.hpp>
#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/godot.hpp>
#include <gdextension_interface.h>
#include <godot_cpp/variant/dictionary.hpp>
#include <godot_cpp/variant/packed_byte_array.hpp>
#include <godot_cpp/variant/packed_float32_array.hpp>
#include <godot_cpp/variant/packed_int32_array.hpp>
#include <godot_cpp/variant/string.hpp>

#include <onnxruntime_cxx_api.h>

#include <array>
#include <chrono>
#include <cstring>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

using namespace godot;

namespace {

std::wstring utf8_to_wide(const std::string &s) {
#ifdef _WIN32
	int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, nullptr, 0);
	if (n <= 0) {
		return std::wstring();
	}
	std::wstring w(static_cast<size_t>(n), L'\0');
	MultiByteToWideChar(CP_UTF8, 0, s.c_str(), -1, w.data(), n);
	if (!w.empty() && w.back() == L'\0') {
		w.pop_back();
	}
	return w;
#else
	return std::wstring(s.begin(), s.end());
#endif
}

} // namespace

class TGNBackend : public RefCounted {
	GDCLASS(TGNBackend, RefCounted)

	struct Impl {
		std::unique_ptr<Ort::Env> env;
		std::unique_ptr<Ort::Session> session;
		std::array<const char *, 5> in_names{ "x", "g", "adj", "nb", "dist" };
		std::array<const char *, 3> out_names{ "logits", "value", "own" };
		std::mutex mu;
		// 当前盘面的静态拓扑（int64，按 ONNX 输入口径缓存；换盘时更新）
		std::vector<int64_t> t_adj;
		std::vector<int64_t> t_nb;
		std::vector<int64_t> t_dist;
		int64_t deg_max = 0;
		bool topo_ready = false;
	};

	Impl *impl = nullptr;
	bool loaded = false;
	String last_error;
	int n = 170;
	int f_in = 28;
	int g_in = 7;
	int threads = 4;

protected:
	static void _bind_methods() {
		ClassDB::bind_method(D_METHOD("load_model", "path", "threads"), &TGNBackend::load_model, DEFVAL(4));
		ClassDB::bind_method(D_METHOD("set_topology", "adj", "nb", "dist", "n", "deg_max"),
				&TGNBackend::set_topology);
		ClassDB::bind_method(D_METHOD("forward", "x", "g"), &TGNBackend::forward);
		ClassDB::bind_method(D_METHOD("is_loaded"), &TGNBackend::is_loaded);
		ClassDB::bind_method(D_METHOD("get_last_error"), &TGNBackend::get_last_error);
		ClassDB::bind_method(D_METHOD("get_shape"), &TGNBackend::get_shape);
	}

public:
	TGNBackend() = default;

	~TGNBackend() override {
		delete impl;
		impl = nullptr;
	}

	bool is_loaded() { return loaded; }
	String get_last_error() { return last_error; }

	Dictionary get_shape() {
		Dictionary d;
		d["n"] = n;
		d["f_in"] = f_in;
		d["g_in"] = g_in;
		return d;
	}

	bool load_model(const String &path, int p_threads = 4) {
		if (impl != nullptr) {
			delete impl;
			impl = nullptr;
			loaded = false;
		}
		threads = p_threads > 0 ? p_threads : 4;
		last_error = "";
		try {
			impl = new Impl();
			impl->env = std::make_unique<Ort::Env>(ORT_LOGGING_LEVEL_WARNING, "tgn-native");
			Ort::SessionOptions opts;
			opts.SetIntraOpNumThreads(threads);
			opts.SetInterOpNumThreads(1);
			opts.SetExecutionMode(ExecutionMode::ORT_SEQUENTIAL);
			opts.SetGraphOptimizationLevel(GraphOptimizationLevel::ORT_ENABLE_ALL);
			std::string utf8 = path.utf8().get_data();
			std::wstring wpath = utf8_to_wide(utf8);
			impl->session = std::make_unique<Ort::Session>(*impl->env, wpath.c_str(), opts);
			loaded = true;
			return true;
		} catch (const Ort::Exception &e) {
			last_error = String("ORT: ") + e.what();
			if (impl != nullptr) {
				delete impl;
				impl = nullptr;
			}
			loaded = false;
			return false;
		} catch (const std::exception &e) {
			last_error = String("C++: ") + e.what();
			if (impl != nullptr) {
				delete impl;
				impl = nullptr;
			}
			loaded = false;
			return false;
		}
	}

	bool set_topology(const PackedInt32Array &p_adj, const PackedByteArray &p_nb,
			const PackedInt32Array &p_dist, int p_n, int p_deg_max) {
		if (!loaded || impl == nullptr) {
			last_error = "model not loaded";
			return false;
		}
		if (p_n <= 0 || p_deg_max <= 0) {
			last_error = "bad topology shape";
			return false;
		}
		const int64_t want_adj = int64_t(p_n) * p_deg_max;
		const int64_t want_dist = int64_t(p_n) * p_n;
		if (int64_t(p_adj.size()) != want_adj || int64_t(p_nb.size()) != want_adj ||
				int64_t(p_dist.size()) != want_dist) {
			last_error = String("bad topology size: adj=") + String::num_int64(p_adj.size()) +
					" nb=" + String::num_int64(p_nb.size()) +
					" dist=" + String::num_int64(p_dist.size()) +
					" want=" + String::num_int64(want_adj) + "/" + String::num_int64(want_dist);
			return false;
		}
		try {
			std::lock_guard<std::mutex> lock(impl->mu);
			const int32_t *ap = p_adj.ptr();
			const uint8_t *bp = p_nb.ptr();
			const int32_t *dp = p_dist.ptr();
			impl->t_adj.resize(static_cast<size_t>(want_adj));
			impl->t_nb.resize(static_cast<size_t>(want_adj));
			impl->t_dist.resize(static_cast<size_t>(want_dist));
			for (int64_t i = 0; i < want_adj; ++i) {
				impl->t_adj[static_cast<size_t>(i)] = int64_t(ap[i]);
				impl->t_nb[static_cast<size_t>(i)] = bp[i] ? 1 : 0;
			}
			for (int64_t i = 0; i < want_dist; ++i) {
				impl->t_dist[static_cast<size_t>(i)] = int64_t(dp[i]);
			}
			impl->deg_max = p_deg_max;
			impl->topo_ready = true;
			n = p_n;
			return true;
		} catch (const std::exception &e) {
			last_error = String("C++: ") + e.what();
			return false;
		}
	}

	Dictionary forward(const PackedFloat32Array &x, const PackedFloat32Array &g) {
		Dictionary ret;
		if (!loaded || impl == nullptr) {
			ret["error"] = last_error.is_empty() ? String("model not loaded") : last_error;
			return ret;
		}
		const int64_t want_x = int64_t(n) * f_in;
		const int64_t want_g = g_in;
		if (x.size() != want_x || g.size() != want_g) {
			ret["error"] = String("bad input size: x=") + String::num_int64(x.size()) +
					" g=" + String::num_int64(g.size());
			return ret;
		}
		try {
			std::lock_guard<std::mutex> lock(impl->mu);
			if (!impl->topo_ready) {
				ret["error"] = String("topology not set");
				return ret;
			}
			auto t0 = std::chrono::steady_clock::now();
			Ort::MemoryInfo mem = Ort::MemoryInfo::CreateCpu(OrtArenaAllocator, OrtMemTypeDefault);
			std::array<int64_t, 3> x_shape{ 1, n, f_in };
			std::array<int64_t, 2> g_shape{ 1, g_in };
			const int64_t deg = impl->deg_max;
			std::array<int64_t, 2> adj_shape{ n, deg };
			std::array<int64_t, 2> dist_shape{ n, n };
			std::array<Ort::Value, 5> inputs{
				Ort::Value::CreateTensor<float>(mem, const_cast<float *>(x.ptr()), x.size(),
						x_shape.data(), x_shape.size()),
				Ort::Value::CreateTensor<float>(mem, const_cast<float *>(g.ptr()), g.size(),
						g_shape.data(), g_shape.size()),
				Ort::Value::CreateTensor<int64_t>(mem, impl->t_adj.data(), impl->t_adj.size(),
						adj_shape.data(), adj_shape.size()),
				Ort::Value::CreateTensor<int64_t>(mem, impl->t_nb.data(), impl->t_nb.size(),
						adj_shape.data(), adj_shape.size()),
				Ort::Value::CreateTensor<int64_t>(mem, impl->t_dist.data(), impl->t_dist.size(),
						dist_shape.data(), dist_shape.size())
			};
			auto outputs = impl->session->Run(Ort::RunOptions{ nullptr },
					impl->in_names.data(), inputs.data(), inputs.size(),
					impl->out_names.data(), impl->out_names.size());
			if (outputs.size() != 3) {
				ret["error"] = String("bad output count");
				return ret;
			}
			auto copy_out = [](const Ort::Value &v, int64_t count) {
				PackedFloat32Array a;
				a.resize(count);
				const float *p = v.GetTensorData<float>();
				if (p != nullptr) {
					std::memcpy(a.ptrw(), p, static_cast<size_t>(count) * sizeof(float));
				}
				return a;
			};
			PackedFloat32Array logits = copy_out(outputs[0], n + 1);
			PackedFloat32Array value = copy_out(outputs[1], 1);
			PackedFloat32Array own = copy_out(outputs[2], n);
			auto t1 = std::chrono::steady_clock::now();
			double ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
			ret["logits"] = logits;
			ret["value"] = value;
			ret["own"] = own;
			ret["ms"] = ms;
			return ret;
		} catch (const Ort::Exception &e) {
			ret["error"] = String("ORT: ") + e.what();
			return ret;
		} catch (const std::exception &e) {
			ret["error"] = String("C++: ") + e.what();
			return ret;
		}
	}
};

void initialize_tgn_native_module(ModuleInitializationLevel p_level) {
	if (p_level != MODULE_INITIALIZATION_LEVEL_SCENE) {
		return;
	}
	GDREGISTER_CLASS(TGNBackend);
}

extern "C" {
GDExtensionBool GDE_EXPORT tgn_native_library_init(
		GDExtensionInterfaceGetProcAddress p_get_proc_address,
		GDExtensionClassLibraryPtr p_library,
		GDExtensionInitialization *r_initialization) {
	godot::GDExtensionBinding::InitObject init_obj(p_get_proc_address, p_library, r_initialization);
	init_obj.register_initializer(initialize_tgn_native_module);
	init_obj.set_minimum_library_initialization_level(MODULE_INITIALIZATION_LEVEL_SCENE);
	return init_obj.init();
}
}
