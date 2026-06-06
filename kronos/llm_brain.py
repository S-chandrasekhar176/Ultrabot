"""
kronos/llm_brain.py
-------------------
Kronos Brain powered by Large Language Models.
Uses Groq, OpenAI, Anthropic, or Gemini to analyze market data
and make intelligent trading decisions.
"""
from __future__ import annotations

import json
import logging
from typing import List, Optional

from core.config import Config
from models.signals import Bar, KronosSignal, ScanResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are Kronos, an expert NSE India algorithmic trader.
Analyze the stock data and decide: LONG, SHORT, or WAIT.

RULES:
- Only suggest trades with risk/reward >= 1:2
- Stop loss must be logical (below support for long, above resistance for short)
- Consider volume, momentum, and market regime

RESPOND WITH ONLY THIS JSON FORMAT (no markdown, no explanation outside JSON):
{"action": "LONG", "symbol": "RELIANCE", "entry": 2850.00, "stop_loss": 2800.00, "target": 2950.00, "confidence": 0.75, "pattern": "breakout", "regime": "trending", "rationale": "Brief reason"}

If no good setup exists:
{"action": "WAIT", "symbol": "", "entry": 0, "stop_loss": 0, "target": 0, "confidence": 0, "pattern": "", "regime": "", "rationale": "No clear setup"}"""


class KronosLLMBrain:
    """Kronos Brain powered by LLMs."""

    # Model names for each provider
    MODELS = {
        "groq": ["llama-3.1-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768"],
        "openai": ["gpt-4o-mini", "gpt-4o", "gpt-3.5-turbo"],
        "anthropic": ["claude-3-haiku-20240307", "claude-3-5-sonnet-20241022"],
        "gemini": ["gemini-1.5-flash", "gemini-1.5-pro"],
    }

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self._client = None
        self._provider = "none"
        self._model = ""
        self._initialize_client()

    def _initialize_client(self) -> None:
        """Initialize the best available LLM client."""
        # Priority: Groq (fastest) > OpenAI > Anthropic > Gemini
        if self.cfg.groq_api_key:
            try:
                from groq import Groq
                self._client = Groq(api_key=self.cfg.groq_api_key)
                self._provider = "groq"
                self._model = self.MODELS["groq"][0]
                logger.info(f"Kronos Brain: Groq ready (model: {self._model})")
                return
            except Exception as e:
                logger.warning(f"Groq init failed: {e}")

        if self.cfg.openai_api_key:
            try:
                from openai import OpenAI
                self._client = OpenAI(api_key=self.cfg.openai_api_key)
                self._provider = "openai"
                self._model = self.MODELS["openai"][0]
                logger.info(f"Kronos Brain: OpenAI ready (model: {self._model})")
                return
            except Exception as e:
                logger.warning(f"OpenAI init failed: {e}")

        if self.cfg.anthropic_api_key:
            try:
                import anthropic
                self._client = anthropic.Anthropic(api_key=self.cfg.anthropic_api_key)
                self._provider = "anthropic"
                self._model = self.MODELS["anthropic"][0]
                logger.info(f"Kronos Brain: Anthropic ready (model: {self._model})")
                return
            except Exception as e:
                logger.warning(f"Anthropic init failed: {e}")

        if self.cfg.gemini_api_key:
            try:
                import google.generativeai as genai
                genai.configure(api_key=self.cfg.gemini_api_key)
                self._client = genai.GenerativeModel(self.MODELS["gemini"][0])
                self._provider = "gemini"
                self._model = self.MODELS["gemini"][0]
                logger.info(f"Kronos Brain: Gemini ready (model: {self._model})")
                return
            except Exception as e:
                logger.warning(f"Gemini init failed: {e}")

        logger.warning("Kronos Brain: No LLM API key found. Using rule-based fallback.")

    @property
    def is_ai_ready(self) -> bool:
        return self._client is not None

    def analyze_symbol(self, symbol: str, bars: List[Bar]) -> Optional[KronosSignal]:
        """Use LLM to analyze a symbol and generate a trading signal."""
        if not self._client:
            return None

        # Prepare data summary
        recent = bars[-20:]
        closes = [b.close for b in recent]
        volumes = [b.volume for b in recent]
        current = closes[-1]
        change_pct = ((closes[-1] - closes[0]) / closes[0]) * 100
        avg_vol = sum(volumes) / len(volumes) if volumes else 0
        high_20 = max(b.high for b in recent)
        low_20 = min(b.low for b in recent)

        user_msg = f"""Symbol: {symbol}
Current Price: {current:.2f}
20-bar High: {high_20:.2f}
20-bar Low: {low_20:.2f}
20-bar Change: {change_pct:+.2f}%
Avg Volume: {avg_vol:.0f}
Latest Volume: {volumes[-1]}

Last 5 bars:
"""
        for b in recent[-5:]:
            user_msg += f"O:{b.open:.1f} H:{b.high:.1f} L:{b.low:.1f} C:{b.close:.1f} V:{b.volume}\n"

        user_msg += "\nAnalyze this stock and provide your trading decision as JSON."

        try:
            response_text = self._call_llm(user_msg)
            if not response_text:
                return None

            # Parse JSON - handle various LLM output formats
            clean = response_text.strip()
            if "```json" in clean:
                clean = clean.split("```json")[1].split("```")[0]
            elif "```" in clean:
                clean = clean.split("```")[1].split("```")[0]
            
            # Find the JSON object
            start = clean.find("{")
            end = clean.rfind("}") + 1
            if start >= 0 and end > start:
                clean = clean[start:end]
            
            data = json.loads(clean)

            if data.get("action") == "WAIT" or not data.get("action"):
                logger.info(f"Kronos AI: {symbol} - WAIT")
                return None

            action = data.get("action", "").upper()
            if action not in ("LONG", "SHORT"):
                return None

            signal = KronosSignal(
                symbol=symbol,
                direction=action,
                instrument="EQ",
                entry=float(data.get("entry", current)),
                stop_loss=float(data.get("stop_loss", 0)),
                target=float(data.get("target", 0)),
                confidence=float(data.get("confidence", 0.5)),
                pattern=data.get("pattern", "ai_detected"),
                strategy_tag="kronos_ai",
                regime=data.get("regime", "unknown"),
                rationale=data.get("rationale", "Kronos AI signal"),
            )

            # Validate basic sanity
            if signal.entry <= 0 or signal.stop_loss <= 0 or signal.target <= 0:
                return None
            if signal.direction == "LONG" and signal.stop_loss >= signal.entry:
                return None
            if signal.direction == "SHORT" and signal.stop_loss <= signal.entry:
                return None

            logger.info(f"Kronos AI Signal: {symbol} {signal.direction} @ {signal.entry:.2f} conf={signal.confidence:.2f}")
            return signal

        except json.JSONDecodeError as e:
            logger.error(f"Kronos AI JSON parse error for {symbol}: {e} | Response: {response_text[:200]}")
            return None
        except Exception as e:
            logger.error(f"Kronos AI error for {symbol}: {e}")
            return None

    def _call_llm(self, user_message: str) -> Optional[str]:
        """Call the configured LLM provider with fallback models."""
        models_to_try = self.MODELS.get(self._provider, [])
        
        for model in models_to_try:
            try:
                if self._provider == "groq":
                    response = self._client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_message},
                        ],
                        temperature=0.1,
                        max_tokens=300,
                    )
                    return response.choices[0].message.content

                elif self._provider == "openai":
                    response = self._client.chat.completions.create(
                        model=model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": user_message},
                        ],
                        temperature=0.1,
                        max_tokens=300,
                    )
                    return response.choices[0].message.content

                elif self._provider == "anthropic":
                    response = self._client.messages.create(
                        model=model,
                        max_tokens=300,
                        system=SYSTEM_PROMPT,
                        messages=[{"role": "user", "content": user_message}],
                    )
                    return response.content[0].text

                elif self._provider == "gemini":
                    response = self._client.generate_content(
                        SYSTEM_PROMPT + "\n\n" + user_message
                    )
                    return response.text

            except Exception as e:
                logger.warning(f"Model {model} failed: {e}. Trying next...")
                continue
        
        logger.error(f"All models failed for provider {self._provider}")
        return None

    def scan_market(self, symbols: List[str], bars_data: dict) -> List[ScanResult]:
        """AI-powered market scan."""
        results = []
        for symbol in symbols:
            bars = bars_data.get(symbol, [])
            if len(bars) < 20:
                continue
            signal = self.analyze_symbol(symbol, bars)
            if signal:
                results.append(ScanResult(
                    symbol=symbol, score=signal.confidence, regime=signal.regime,
                    top_pattern=signal.pattern, top_confidence=signal.confidence,
                    volume_ratio=1.0, gap_pct=0.0, notes=signal.rationale,
                ))
        results.sort(key=lambda r: r.score, reverse=True)
        return results


def test_api_key(provider: str, api_key: str) -> dict:
    """
    Test if an API key works. Returns dict with success, message, models.
    Called from GUI settings page.
    """
    result = {"success": False, "message": "", "models": []}
    
    try:
        if provider == "Groq":
            from groq import Groq
            client = Groq(api_key=api_key)
            # Try with the most reliable model
            for model in ["llama-3.1-8b-instant", "llama-3.1-70b-versatile", "mixtral-8x7b-32768"]:
                try:
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": "Say OK"}],
                        max_tokens=5,
                    )
                    if resp.choices[0].message.content:
                        result["success"] = True
                        result["message"] = f"Connected! Working model: {model}"
                        result["models"] = KronosLLMBrain.MODELS["groq"]
                        return result
                except Exception as e:
                    err_msg = str(e)
                    if "400" in err_msg:
                        result["message"] = f"Model {model}: Bad request. Key may be invalid."
                    elif "401" in err_msg:
                        result["message"] = "Invalid API key"
                        return result
                    elif "429" in err_msg:
                        result["message"] = "Rate limited - key works but wait a minute"
                        result["success"] = True
                        result["models"] = KronosLLMBrain.MODELS["groq"]
                        return result
                    continue
            if not result["success"]:
                result["message"] = "Key accepted but no models available. Check Groq console."

        elif provider == "OpenAI":
            from openai import OpenAI
            client = OpenAI(api_key=api_key)
            resp = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": "Say OK"}],
                max_tokens=5,
            )
            result["success"] = True
            result["message"] = f"Connected! Response: {resp.choices[0].message.content}"
            result["models"] = KronosLLMBrain.MODELS["openai"]

        elif provider == "Anthropic":
            import anthropic
            client = anthropic.Anthropic(api_key=api_key)
            resp = client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=10,
                messages=[{"role": "user", "content": "Say OK"}],
            )
            result["success"] = True
            result["message"] = f"Connected! Response: {resp.content[0].text}"
            result["models"] = KronosLLMBrain.MODELS["anthropic"]

        elif provider == "Gemini":
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            model = genai.GenerativeModel("gemini-1.5-flash")
            resp = model.generate_content("Say OK")
            result["success"] = True
            result["message"] = f"Connected! Response: {resp.text}"
            result["models"] = KronosLLMBrain.MODELS["gemini"]

    except Exception as e:
        err = str(e)
        if "401" in err or "auth" in err.lower():
            result["message"] = "Invalid API key"
        elif "429" in err:
            result["message"] = "Rate limited - key works but slow down"
            result["success"] = True
        else:
            result["message"] = f"Error: {err[:100]}"

    return result