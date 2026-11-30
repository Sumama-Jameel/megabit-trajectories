import importlib.util, os, sys, unittest
sys.path.insert(0, os.getcwd())
path = sys.argv[1]
spec = importlib.util.spec_from_file_location("megabit_probe_target", path)
mod = importlib.util.module_from_spec(spec)
sys.modules["megabit_probe_target"] = mod
spec.loader.exec_module(mod)
loader = unittest.TestLoader()
suite = loader.loadTestsFromModule(mod)
count = suite.countTestCases()
print("MEGABIT_PROBE_COUNT", count)
sys.exit(0 if count >= 1 else 3)
