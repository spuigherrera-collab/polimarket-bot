"""
SentimentAnalyzer — uses Claude (Haiku) to score news articles against
a prediction-market question.

Prompt contract:
  Given a prediction market question and a news headline, Claude returns:
    sentimiento: YES | NO | NEUTRAL
    confianza:   0-100
    resumen:     one-line explanation

The aggregate_sentiment() method collapses per-article scores into a
single sentiment_score (-1 … 1) and human-readable label, taking into
account the opportunity *side* (YES bet vs NO bet).
"""
import logging
from typing import Dict, List

logger = logging.getLogger(__name__)

# Maps raw score → Spanish label
_LABELS = [
    (0.6,  "Muy positivo"),
    (0.2,  "Positivo"),
    (-0.2, "Neutro"),
    (-0.6, "Negativo"),
    (-1.1, "Muy negativo"),
]


class SentimentAnalyzer:

    # ------------------------------------------------------------------ #
    #  Per-article Claude call
    # ------------------------------------------------------------------ #

    async def analyze_article(
        self,
        market_question: str,
        article_title: str,
        end_date=None,
    ) -> Dict:
        """
        Ask Claude whether this news headline supports a YES or NO resolution.

        Returns:
          {direction: "YES"|"NO"|"NEUTRAL", confidence: int 0-100, summary: str}
        """
        try:
            import anthropic
            client = anthropic.AsyncAnthropic()  # picks up ANTHROPIC_API_KEY from env

            expiry_line = ""
            if end_date is not None:
                try:
                    expiry_line = f"\nFecha de vencimiento del mercado: {end_date.strftime('%d %b %Y')}"
                except Exception:
                    pass

            prompt = (
                f"Eres un analista experto en mercados de predicción de política, economía y deportes.\n\n"
                f"Mercado de predicción: {market_question}{expiry_line}\n\n"
                f"Noticia a analizar: {article_title}\n\n"
                f"Determina si esta noticia hace más probable que el mercado resuelva YES o NO. "
                f"Considera el contexto actual, el tiempo hasta el vencimiento y la relevancia directa.\n\n"
                f"Responde con exactamente este formato (sin texto adicional):\n"
                f"sentimiento: YES/NO/NEUTRAL\n"
                f"confianza: 0-100\n"
                f"resumen: [una frase explicando el impacto en el mercado]"
            )

            message = await client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=150,
                messages=[{"role": "user", "content": prompt}],
            )

            return self._parse_response(message.content[0].text)

        except Exception as exc:
            logger.error("Claude sentiment analysis failed: %s", exc)
            return {"direction": "NEUTRAL", "confidence": 0, "summary": "Error en análisis"}

    # ------------------------------------------------------------------ #
    #  Aggregation
    # ------------------------------------------------------------------ #

    def aggregate_sentiment(self, articles: List[Dict], opportunity_side: str) -> Dict:
        """
        Aggregate per-article sentiments into a single score for an opportunity.

        *opportunity_side* is "YES" or "NO" — news that favors the same
        direction as the bet is treated as positive signal.

        Returns:
          {score: float (-1…1), label: str, news_count: int}
        """
        if not articles:
            return {"score": 0.0, "label": "Neutro", "news_count": 0}

        total = 0.0
        for a in articles:
            direction = (a.get("sentiment_direction") or "NEUTRAL").upper()
            conf = (a.get("sentiment_confidence") or 50) / 100.0

            if direction == "YES":
                raw = conf
            elif direction == "NO":
                raw = -conf
            else:
                raw = 0.0

            # Flip sign if the opportunity recommends going NO
            if opportunity_side == "NO":
                raw = -raw

            total += raw

        score = round(total / len(articles), 3)
        return {"score": score, "label": self._score_to_label(score), "news_count": len(articles)}

    def compute_adjusted_confidence(
        self, price_confidence: float, sentiment_score: float
    ) -> float:
        """
        Combined confidence: 60 % price-based + 40 % sentiment-based.

        sentiment_score is -1…1; normalise to 0…1 before blending.
        """
        sentiment_component = (sentiment_score + 1.0) / 2.0  # → [0, 1]
        adjusted = 0.6 * price_confidence + 0.4 * sentiment_component
        return round(min(1.0, max(0.0, adjusted)), 3)

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _parse_response(self, text: str) -> Dict:
        result: Dict = {"direction": "NEUTRAL", "confidence": 50, "summary": ""}
        for line in text.strip().splitlines():
            line = line.strip()
            if line.lower().startswith("sentimiento:"):
                val = line.split(":", 1)[1].strip().upper()
                if val in ("YES", "NO", "NEUTRAL"):
                    result["direction"] = val
            elif line.lower().startswith("confianza:"):
                try:
                    result["confidence"] = min(100, max(0, int(line.split(":", 1)[1].strip())))
                except ValueError:
                    pass
            elif line.lower().startswith("resumen:"):
                result["summary"] = line.split(":", 1)[1].strip()
        return result

    def _score_to_label(self, score: float) -> str:
        for threshold, label in _LABELS:
            if score > threshold:
                return label
        return "Muy negativo"
