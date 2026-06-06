"""
healthcheck.py
--------------
System health diagnostics.
Run this before starting the trading engine to verify all components.
"""
from __future__ import annotations

import sys
import logging

logger = logging.getLogger(__name__)

def check_python_version() -> bool:
    """Check Python version is 3.10+."""
    version = sys.version_info
    ok = version.major >= 3 and version.minor >= 10
    print(f"  {'✅' if ok else '❌'} Python {version.major}.{version.minor}.{version.micro}")
    return ok

def check_dependencies() -> bool:
    """Check required packages are installed."""
    required = ["yaml", "dotenv", "pandas", "numpy", "requests"]
    ok = True
    for pkg in required:
        try:
            __import__(pkg if pkg != "yaml" else "pyyaml" if pkg != "dotenv" else "python_dotenv")
            print(f"  ✅ {pkg}")
        except ImportError:
            # Fallback check
            try:
                if pkg == "yaml": __import__("yaml")
                elif pkg == "dotenv": __import__("dotenv")
                else: __import__(pkg)
                print(f"  ✅ {pkg}")
            except ImportError:
                print(f"  ❌ {pkg} — MISSING")
                ok = False
    return ok

def check_config() -> bool:
    """Check config files exist and load properly."""
    try:
        from core.config import load_config
        cfg = load_config()
        print(f"  ✅ Config loaded | capital=₹{cfg.capital:,.0f} | mode={cfg.broker.mode}")
        return True
    except Exception as e:
        print(f"  ❌ Config error: {e}")
        return False

def check_models() -> bool:
    """Check signals/models module."""
    try:
        from models.signals import BotState, KronosSignal, Position
        print("  ✅ Models imported successfully")
        return True
    except Exception as e:
        print(f"  ❌ Models error: {e}")
        return False

def check_risk_engine() -> bool:
    """Check risk engine runs."""
    try:
        from risk.risk_engine import validate
        print("  ✅ Risk engine imported")
        return True
    except Exception as e:
        print(f"  ❌ Risk engine error: {e}")
        return False

def check_broker() -> bool:
    """Check broker can be created."""
    try:
        from broker.factory import create_broker
        b = create_broker("paper")
        b.connect()
        print(f"  ✅ Paper broker created and connected")
        return True
    except Exception as e:
        print(f"  ❌ Broker error: {e}")
        return False

def run_healthcheck() -> bool:
    """Run all health checks. Returns True if all pass."""
    print("\n" + "=" * 50)
    print("UltraBot Health Check")
    print("=" * 50 + "\n")

    results = []

    print("1. Python Version:")
    results.append(check_python_version())

    print("\n2. Dependencies:")
    results.append(check_dependencies())

    print("\n3. Configuration:")
    results.append(check_config())

    print("\n4. Data Models:")
    results.append(check_models())

    print("\n5. Risk Engine:")
    results.append(check_risk_engine())

    print("\n6. Broker:")
    results.append(check_broker())

    print("\n" + "=" * 50)
    if all(results):
        print("ALL CHECKS PASSED ✅ — Ready to trade")
        print("=" * 50 + "\n")
        return True
    else:
        print("SOME CHECKS FAILED ❌ — Fix before trading")
        print("=" * 50 + "\n")
        return False

if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    run_healthcheck()