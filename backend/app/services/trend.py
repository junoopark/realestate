"""변화율을 한 낱말로 읽는 규칙. 지나간 동향(지역 브리핑)과 예측 지표가 같은 눈금을 쓴다.

기간이 1~24개월로 달라도 같은 뜻으로 읽히도록 월평균 변화율(%)로 정한다. 눈금은 홈 '동향 및 전망'(frontend/js/home-outlook.js)의 것이다.
화면에 보이는 숫자와 낱말이 어긋나지 않게, 화면에 적는 자리수(소수 둘째 자리)로 반올림한 값으로 정한다.
"""

STEPS = ((0.8, "큰 폭 상승"), (0.3, "상승"), (0.08, "완만한 상승"), (-0.08, "보합"), (-0.3, "완만한 하락"), (-0.8, "하락"))
WORDS = tuple(word for _, word in STEPS) + ("큰 폭 하락",)


def trend_word(change: float, months: int) -> str:
    """change: 기간 전체의 변화율(%), months: 그 기간의 개월 수."""
    monthly = round(change / months, 2)
    for floor, word in STEPS:
        # 보합과 하락 쪽은 경계 값을 아래 단계로 본다(−0.08% 는 완만한 하락). 상승 쪽은 경계 값을 그 단계로 본다(+0.08% 는 완만한 상승).
        if monthly >= floor if floor > 0 else monthly > floor:
            return word
    return WORDS[-1]
