Сбор данных закончен, привожу итог. Открытый API hh.ru и статьи Хабра вернули 403, поэтому числа взяты со страниц поиска hh.ru, которые видит анонимный пользователь (19.12.2026, поиск по названию вакансии, вся Россия). Эти числа выглядят сильно заниженными, их стоит использовать только для сравнения ролей между собой.

| Метрика | Backend Developer | ML Engineer | Data Analyst |
|---|---|---|---|
| Открытые вакансии, РФ | [181](https://hh.ru/search/vacancy?text=backend&area=113&search_field=name) | [198](https://hh.ru/search/vacancy?text=ML+OR+%22machine+learning%22+OR+%22%D0%BC%D0%B0%D1%88%D0%B8%D0%BD%D0%BD%D0%BE%D0%B3%D0%BE+%D0%BE%D0%B1%D1%83%D1%87%D0%B5%D0%BD%D0%B8%D1%8F%22&area=113&search_field=name) | [280](https://hh.ru/search/vacancy?text=%22data+analyst%22+OR+%22%D0%B0%D0%BD%D0%B0%D0%BB%D0%B8%D1%82%D0%B8%D0%BA+%D0%B4%D0%B0%D0%BD%D0%BD%D1%8B%D1%85%22&area=113&search_field=name) |
| Из них удалёнка | [86](https://hh.ru/search/vacancy?text=backend&area=113&search_field=name&schedule=remote) (48%) | 74 (37%) | 64 (23%) |
| Новые за 7 дней | 79* | 69 | 94 |
| Без опыта (доля джунов) | 0* (0%) | 6 (3%) | 15 (5%) |
| Медиана, RUB (n) | **230 000 ₽** (n=24) | **232 500 ₽** (n=16) | **120 000 ₽** (n=33) |
| Медиана, USD (n) | 2 875 $ (n=2) | — (n=0) | — (n=0) |
| Топ-5 навыков | PostgreSQL, Git, JavaScript, SQL, Docker ¹ | Python, Docker, LLM/NLP, MLOps/Kubernetes, PostgreSQL ² | MS Excel, аналитическое мышление, SQL, MS Office, документация ¹ |

\* В ответе hh.ru для этих двух запросов регион определился как «Москва», а не вся Россия.

Как считались медианы:
- Взяты вакансии с указанной зарплатой. Анонимно hh.ru показывает только первые 2 страницы, то есть максимум 40 вакансий на роль.
- Дубли одной вакансии в разных городах удалены.
- Для вилки берётся середина, для «от/до» — указанная граница. Суммы «на руки» и «до вычета» смешаны.
- Из ML исключены нерелевантные вакансии, например PM, QA и «обмотчик».

Источники навыков:
- ¹ Рейтинг [поисквакансий.рф](https://xn----8sbag2aehcd5adl2ah.xn--p1ai/market-analytics/backend-razrabotchik), построенный по hh.ru: Backend — сентябрь 2026, Data Analyst — [ноябрь 2026](https://xn----8sbag2aehcd5adl2ah.xn--p1ai/market-analytics/data-analitik).
- ² Точного рейтинга для ML найти не удалось. Список собран из нескольких источников и надёжен меньше двух других: доля Docker 40% и PostgreSQL 18,7% взяты из сниппета [разбора ~100 тыс. вакансий hh.ru за 1 кв. 2026](https://habr.com/ru/articles/1023566/), остальное — из [обзора ИТМО](https://dzen.guru/news/ml-inzhener-i-ai-inzhener-itmo-razobral-vakansii-hhru-dzhunov-zhdut-ii-agenty).

**Сводка**
- Backend и ML платят примерно одинаково, около 230 тыс. ₽. Data Analyst получает почти вдвое меньше, около 120 тыс. ₽, при этом у него больше всего вакансий.
- Начинающим проще всего войти в аналитику данных: там 5% вакансий без опыта, а ещё 23% по отдельной выдаче hh.ru. В Backend и ML вакансий без опыта почти нет (0–3%), и даже «джуновские» ML-вакансии требуют 1–3 года опыта.
- Больше всего удалёнки в Backend (около половины вакансий), меньше всего в аналитике (около четверти).
- Вакансий в USD почти нет: 2 в Backend и ни одной в двух других ролях. Медиану в долларах на таком объёме считать нельзя.
- Для сравнения, общая медиана IT по Хабр Карьере за 1-е полугодие 2026 — 191 тыс. ₽, по разработке — 223 тыс. ₽ ([tproger](https://tproger.ru/articles/rynok-it-i-zarplaty-razrabotchikov-v-2027-godu-itogi-polugodiya-2)). Медиана Backend в этой выборке с ней сходится. Зарплаты по отдельным ролям в калькуляторе Хабра скрыты от анонимных пользователей, но там видно размер выборки: Backend — 7 217 анкет, Data Analyst — 1 119.

Для точных цифр нужен доступ к `api.hh.ru` с собственным User-Agent через curl или скрипт. С таким доступом можно взять всю выборку вместо 40 вакансий и посчитать топ навыков по полю `key_skills`. Если нужно, напишу такой скрипт.

Sources:
- [hh.ru — поиск вакансий](https://hh.ru/search/vacancy)
- [поисквакансий.рф — Backend](https://xn----8sbag2aehcd5adl2ah.xn--p1ai/market-analytics/backend-razrabotchik), [Data Analyst](https://xn----8sbag2aehcd5adl2ah.xn--p1ai/market-analytics/data-analitik)
- [Хабр: анализ 100 тыс. вакансий hh.ru, Q1 2026](https://habr.com/ru/articles/1023566/)
- [ИТМО о вакансиях ML/AI-инженеров](https://dzen.guru/news/ml-inzhener-i-ai-inzhener-itmo-razobral-vakansii-hhru-dzhunov-zhdut-ii-agenty)
- [tproger: зарплаты разработчиков, итоги полугодия 2026](https://tproger.ru/articles/rynok-it-i-zarplaty-razrabotchikov-v-2027-godu-itogi-polugodiya-2)
- [Хабр Карьера — зарплаты](https://career.habr.com/salaries)
- [career.hh.ru — Аналитик данных](https://career.hh.ru/profession/6)