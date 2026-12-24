"""`careerflow salaries --offer 450k`: where a sum stands among the salaries that open vacancies state."""
from typing import Any

from careerflow_cli.api import CURRENCY_TO_KZT
from careerflow_cli.charts import fmt_count, fmt_money
from careerflow_cli.export import parse_min_salary

FEW = 10


def parse_offer(raw: str, country: str) -> tuple[int, str]:
    """The sum in the currency of the market; ValueError for what is not a sum."""
    currency = 'RUB' if country == 'ru' else 'KZT'
    try:
        amount = round(parse_min_salary(raw, default_country=country) / CURRENCY_TO_KZT[currency])
    except ValueError as error:
        raise ValueError(str(error).replace('--min-salary', '--offer')) from None
    return amount, currency


def compare_offer(amount: int, currency: str, pay: dict[str, Any] | None) -> dict[str, Any]:
    """Only the quartiles are known, so no exact place is named: below, within or above the middle half."""
    answer: dict[str, Any] = {'amount': amount, 'currency': currency, 'position': None, 'median_diff_pct': None}
    if pay:
        median = pay['median']
        answer['position'] = 'below_middle_half' if amount < pay['p25'] else 'above_middle_half' if amount > pay['p75'] else 'middle_half'
        answer['median_diff_pct'] = round(100 * (amount - median) / median) if median else None
    return answer


def offer_text(answer: dict[str, Any], pay: dict[str, Any] | None, cli: dict[str, str]) -> str:
    currency = answer['currency']
    head = cli['offer_head'].format(amount=fmt_money(answer['amount'], currency))
    if not pay:
        return f"{head} {cli['offer_none']}"
    difference = answer['median_diff_pct'] or 0
    if answer['position'] == 'middle_half':
        key = 'offer_equal' if not difference else 'offer_below' if difference < 0 else 'offer_above'
    else:
        key = 'offer_low' if answer['position'] == 'below_middle_half' else 'offer_high'
    text = f"{head} {cli[key].format(percent=abs(difference))} " + cli['offer_detail'].format(
        median=fmt_money(pay['median'], currency), low=fmt_count(pay['p25']), high=fmt_money(pay['p75'], currency), count=fmt_count(pay['count']))
    if answer['amount'] < pay['p25'] / 20:
        text += f" {cli['offer_partial']}"
    elif pay['count'] < FEW:
        text += f" {cli['offer_few']}"
    return text
