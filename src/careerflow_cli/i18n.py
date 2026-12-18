"""Three-language UI strings (en, ru, kk) for the CareerFlow CLI and TUI."""
from datetime import date

TEXT: dict[str, dict[str, object]] = {
    'en': {
        'tabs': {'market': 'MARKET', 'juniors': 'JUNIORS', 'vacancies': 'VACANCIES', 'match': 'MATCH', 'applications': 'APPS'},
        'tabs_short': {'market': 'Mkt', 'juniors': 'Jun', 'vacancies': 'Vac', 'match': 'Mat', 'applications': 'App'},
        'keys': {
            'market': 'Market', 'juniors': 'Juniors', 'vacancies': 'Vacancies', 'match': 'Match', 'applications': 'Apps',
            'open': 'Open URL', 'track': 'Track', 'done': 'Mark done', 'exp': '1-3 yrs', 'telegram': 'Telegram', 'search': 'Search',
            'lang': 'Lang', 'help': 'Help', 'refresh': 'Refresh', 'quit': 'Quit',
        },
        'all_professions': 'All professions',
        'all_places': 'All places', 'kz': 'KZ', 'remote': 'Remote', 'junior': 'Junior',
        'juniors_only': 'Juniors only', 'plus_1_3': 'Plus 1-3 yrs',
        'salary_only': 'With salary', 'load_more': 'Load more', 'clear_prof': 'Role: All (p)',
        'picker_title': 'FILTER VACANCIES BY PROFESSION',
        'picker_placeholder': 'Type name or alias (da, ml, qa, 1c)...',
        'match_vac_btn': 'Vacancies: {role} (v)',
        'match_vac_btn_default': 'View vacancies (v)',
        'match_btn': 'Match',
        'login_btn': 'Sign in to CareerFlow (u)',
        'logout_btn': 'Sign out',
        'login_title': 'SIGN IN TO CAREERFLOW',
        'login_connecting': 'Requesting one-time device code...',
        'login_prompt': 'Confirm this code in your browser to link this terminal:',
        'login_waiting': 'Waiting for browser confirmation...',
        'login_open_browser': 'Open browser',
        'login_cancel': 'Cancel (Esc)',
        'login_unavailable': 'CLI sign-in endpoint is not enabled on this server yet (deploy PR #115 or pass --api-url).',
        'zones': {
            'professions': 'PROFESSIONS',
            'skills': 'TOP SKILLS',
            'sources': 'SOURCES & SALARIES',
            'juniors_prof': 'WHERE ENTRY IS EASIER',
            'juniors_skills': 'JUNIOR SKILLS',
            'juniors_meta': 'SALARIES & EMPLOYERS',
            'vac_detail': 'POSTING INSPECTOR',
            'match_rank': 'RANKED PROFESSIONS',
            'match_gap': 'LEARNING PLAN',
            'apps_list': 'APPLICATIONS',
            'apps_detail': 'APPLICATION INSPECTOR',
        },
        'sort_date': 'Sort: Date', 'sort_salary': 'Sort: Salary', 'sort_match': 'Sort: Match',
        'source_all': 'Source: All (s)', 'source_btn': 'Source: {src} (s)',
        'ready_only': 'Ready ≤1 (f)', 'ready_only_short': '≤1 (f)',
        'ready_no_skills': 'Add skills on Match tab or via `careerflow config --skills` first.',
        'saved_btn': 'Saved (S)',
        'saved_picker_title': 'LOAD SAVED VACANCY SEARCH',
        'saved_picker_empty': 'No saved searches yet. Save one with: careerflow search save da-kz --profession da --place kz',
        'saved_loaded_notify': 'Loaded saved search: {name}',
        'picker_hint': 'Enter: select · ↑/↓: move · Esc: cancel',
        'help_close_hint': 'Esc / ? to close',
        'tables': {
            'market_prof': ('Profession', 'Open', 'Δ'),
            'juniors_prof': ('Profession', 'Jun', 'Open', 'Share'),
            'vac': ('Title', 'Company', 'Fit', 'Place', 'Source'),
            'match': ('#', 'Profession', 'Fit', 'Bar'),
            'apps': ('Title', 'Company', 'Status', 'Updated'),
            'picker': ('Profession', 'Open'),
            'saved_picker': ('Name', 'Filters'),
        },
        'prof_placeholder': 'Filter professions... (Esc to leave)',
        'vac_placeholder': 'Search vacancies via server... (Enter / Esc)',
        'match_placeholder': 'Your skills, comma-separated... (Esc to leave)',
        'open_now': 'Open now', 'in_kz': 'In KZ', 'median_salary': 'Median / mo', 'professions': 'Professions',
        'open_juniors': 'Open to juniors', 'open_juniors_plus': 'Juniors + 1-3 yrs',
        'one_to_three': '1-3 yrs on hh.kz', 'select_role': 'select a role',
        'updated': 'upd {day}', 'open_btn': 'Open original posting (o)', 'track_btn': 'Add to applications (a)', 'telegram_btn': 'Open Telegram bot (t)',
        'apps_signed_out': 'Sign in with `careerflow login` in your terminal to track applications here.',
        'apps_empty': 'No tracked applications yet. Press `a` on any vacancy or run `careerflow apply <url>`.',
        'apps_all': 'All', 'apps_applied': 'Applied', 'apps_interview': 'Interview', 'apps_offer': 'Offer', 'apps_rejected': 'Rejected', 'apps_no_response': 'No reply',
        'apps_total': 'Tracked', 'apps_interviews': 'Interviews', 'apps_offers': 'Offers', 'apps_answer_rate': 'Answer rate',
        'no_vacancies': 'No loaded postings match these filters.',
        'match_hint': 'Enter your skills above or pick a preset to run live matching via careerflow.live.',
        'plan_summary': 'Now {before} of {total} → {after} after plan · ≈ {hours} h',
        'plan_summary_short': '{before}/{total} → {after} after plan · ≈ {hours} h',
        'plan_impact': 'With marked steps: {after} ready (was {before})',
        'plan_pace_end': 'At {weekly} h/wk ends around {day}',
        'plan_fallback_order': 'Order unavailable right now; showing skill groups.',
        'plan_next_step': 'NEXT STEP · 1 of {total}',
        'plan_then': 'THEN',
        'plan_learned': 'LEARNED',
        'plan_open_short': 'open',
        'plan_asked_in': 'asked in {pct}%',
        'plan_only_gap': 'only gap in {n}',
        'plan_hours': '≈ {h} h',
        'plan_by_date': 'by {day}',
        'plan_no_free_course': 'No free course yet: check official docs or free videos.',
        'plan_all_done': 'Every step is marked. Press v for vacancies.',
        'plan_all_covered': 'You already cover all tracked core skills for this profession.',
        'plan_matched': 'Matched',
        'plan_done_count': '{done}/{total} done',
        'plan_mark_done_btn': 'Mark done: {skill} (d)',
        'plan_hint_course': 'o: course',
        'plan_hint_done': 'd: done · D: undo',
        'plan_marked_notify': 'Marked {skill} done',
        'plan_marked_impact_notify': 'Marked {skill} done ({before} → {after} ready vacancies)',
        'plan_unmarked_notify': 'Unmarked {skill}',
        'plan_no_session': 'Run a match while signed in to save step progress.',
        'plan_loading': 'Building learning plan...',
        'help_title': 'CAREERFLOW TERMINAL · KEYBOARD SHORTCUTS',
        'help_body': (
            '  1..5              Tabs: Market, Juniors, Vacancies, Match, Applications\n'
            '  j / k or ↑ / ↓    Move row cursor in the active table\n'
            '  Enter             Select profession or submit skills\n'
            '  /                 Focus search / skills input\n'
            '  Esc               Leave input back to table (or close dialog)\n'
            '  o                 Open selected posting / profession / course URL\n'
            '  v                 Open vacancies for selected role (Match/Market/Juniors)\n'
            '  p                 Filter vacancies by profession (on Vacancies)\n'
            '  s                 Cycle vacancy source filter (on Vacancies)\n'
            '  f                 Toggle ready vacancies (<=1 missing skill, on Vacancies)\n'
            '  S                 Load a saved vacancy search (on Vacancies)\n'
            '  a                 Add selected vacancy to Applications (on Vacancies)\n'
            '  d / D             Mark next plan step done / undo (on Match, signed in)\n'
            '  u                 Sign in to CareerFlow account (or open Apps)\n'
            '  e / t             1-3 yrs toggle / Telegram digest (on Juniors)\n'
            '  l / r / ? / q     Language / Refresh / Help / Quit\n\n'
            'CLI commands:\n'
            '  careerflow digest | compare | skills | salaries | companies\n'
            '  careerflow vacancies | search | new | open | apply | applications\n'
            '  careerflow market | juniors | match | roadmap | courses | login'
        ),
        'months': ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'),
        'cli': {
            'error': 'Error',
            'id_ambiguous': 'ID prefix "{query}" matches multiple entries; provide more characters.',
            'id_not_found': 'No entry matches ID "{query}".',
            'default_user': 'CareerFlow user',
            # whoami
            'whoami_not_signed_in': 'Not signed in.',
            'whoami_run_login': 'Run [bold #FAFAFA]careerflow login[/] to connect your account.',
            'whoami_api': 'API',
            'whoami_telegram': 'Telegram',
            'whoami_linked': 'linked',
            'whoami_not_linked': 'not linked',
            # applications
            'apps_deleted': 'Deleted',
            'apps_updated': 'Updated',
            'apps_update_empty': 'Specify at least one of --status, --reason, or --note.',
            'apps_header': 'Applications',
            'apps_total_lbl': 'total',
            'apps_interviews_lbl': 'interviews',
            'apps_offers_lbl': 'offers',
            'apps_answer_rate_lbl': 'answer rate',
            'apps_empty': 'No tracked applications yet. Add one with `careerflow apply <url>`.',
            'apps_col_id': 'ID',
            'apps_col_title': 'Title',
            'apps_col_company': 'Company',
            'apps_col_status': 'Status',
            'apps_col_note': 'Note / Reason',
            'apps_col_updated': 'Updated',
            'apps_missing_rejections': 'Missing skills in rejections:',
            'status_applied': 'applied',
            'status_interview': 'interview',
            'status_offer': 'offer',
            'status_rejected': 'rejected',
            'status_no_response': 'no_response',
            # history
            'history_empty': 'No saved recommendations yet. Run `careerflow match "python, sql"`.',
            'history_title': 'Saved recommendation history',
            'history_col_id': 'ID',
            'history_col_date': 'Date',
            'history_col_profession': 'Profession',
            'history_col_score': 'Score',
            'history_col_done': 'Done',
            'history_col_skills': 'Skills',
            # roadmap
            'roadmap_empty': 'No saved recommendations yet. Run `careerflow match "python, sql"` first.',
            'roadmap_skill_missing': 'Skill "{skill}" is not in the {profession} roadmap.',
            'roadmap_completed': 'completed',
            'roadmap_session': 'session',
            'roadmap_summary': '[{muted}]You could apply to[/] {before} [{muted}]of[/] {total} [{muted}]vacancies now, to[/] {after} [{muted}]after the whole plan · ≈ {hours} h of study left[/]',
            'roadmap_fallback': 'The order could not be counted right now, so steps follow the skill groups.',
            'roadmap_impact': 'With what you marked: {after} vacancies you could apply to, instead of {before}.',
            'roadmap_pace_end': '[{muted}]At {weekly} h a week the plan ends around[/] {day}',
            'roadmap_only_missing': 'the only missing skill in {n}',
            'roadmap_no_free_course': 'No free course yet: search the official documentation or free videos.',
            'roadmap_all_done_head': 'Every step is marked.',
            'roadmap_all_done_tail': 'See the vacancies: careerflow vacancies',
            'roadmap_pace_val': '{weekly} h a week',
            'roadmap_pace_unset': 'not set',
            'roadmap_remind_on': 'on',
            'roadmap_remind_off': 'off',
            'roadmap_settings': 'Pace: {pace} · Monday Telegram reminder: {reminder}',
            'roadmap_panel_title': 'Learning plan',
            'roadmap_remind_hint': 'The reminder needs a linked chat: careerflow telegram link',
            # courses
            'courses_missing_skill': 'Provide a skill name, e.g. `careerflow courses "power bi"`.',
            'courses_empty': 'No courses found for "{skill}".',
            'courses_title': 'Courses for {skill}',
            'courses_col_course': 'Course',
            'courses_col_platform': 'Platform',
            'courses_col_price': 'Price',
            'courses_col_rating': 'Rating',
            'price_free': 'free',
            'price_paid': 'paid',
            'price_freemium': 'freemium',
            # telegram
            'tg_link_prompt': 'Open this link and press [bold #FAFAFA]Start[/] in Telegram (expires in {mins} min):',
            'tg_unlinked': '[bold {green}]Unlinked[/] Telegram reminders from your account.',
            'tg_not_configured': 'Telegram reminders bot is not configured on this server.',
            'tg_status_linked': 'Telegram reminders: [bold {green}]linked[/]. Run `careerflow telegram unlink` to disconnect.',
            'tg_status_unlinked': 'Telegram reminders: [{muted}]not linked[/]. Run [bold #FAFAFA]careerflow telegram link[/] to connect.',
            # update check
            'update_available': 'Update available: careerflow-cli {current} → {latest} (uv tool upgrade careerflow-cli)',
            # network / API errors
            'err_unreachable': 'Cannot reach {url}. Check your internet connection or try again shortly.',
            'err_cold_start_timeout': 'Timed out waiting for {url}. The server may be waking up from a cold start; wait 20-30 seconds and try again.',
            'err_cold_start_http': '{url} is waking up or temporarily unavailable (HTTP {status}). Wait 20-30 seconds and try again.',
            'err_invalid_response': 'Unexpected response from {url}. The server may be restarting; try again in a moment.',
            'err_rate_limit': 'Rate limit reached. Try again in a minute.',
            'err_auth': 'Authentication required or token expired. Run `careerflow login`.',
            'err_cancelled': 'Cancelled.',
            # vacancies / open / export / apply
            'vac_open_hint': 'Open: careerflow open <N> · Track: careerflow apply <N>',
            'vac_col_salary': 'Salary',
            'vac_col_age': 'Age',
            'vac_hide_applied_needs_login': 'Sign in with `careerflow login` to filter out already-applied vacancies (--hide-applied).',
            'export_append_needs_output': '--append requires -o / --output <path>.',
            'export_written': 'Exported {added} vacancies to {path}.',
            'export_appended': 'Appended {added} new vacancies to {path} ({skipped} duplicates skipped, {total} total).',
            'apply_invalid_target': 'Provide a vacancy URL (https://...) or a number from the last listing (e.g. `careerflow apply 2`).',
            'apply_tracked': 'Tracked',
            'apply_already_tracked': 'Already tracked',
            'open_empty_cache': 'No cached vacancies yet. Run `careerflow vacancies` first.',
            'open_out_of_range': 'Vacancy #{index} is out of range (last listing had {total}).',
            'open_no_url': 'Vacancy #{index} has no URL.',
            'open_opened': 'Opened',
            'vac_limit_range': '--limit must be between 1 and {max_limit}.',
            'vac_col_fit': 'Fit',
            'vac_col_missing': 'Missing',
            'vac_top_missing': 'Most often missing in these vacancies:',
            'vac_all_skills_covered': 'No missing skills across these vacancies.',
            'vac_no_skills_for_fit': 'No skills found for fit calculation. Pass --skills "python, sql", set config skills, or sign in.',
            'vac_missing_max_negative': '--missing-max must be 0 or greater.',
            # saved searches & new
            'search_saved': 'Saved search',
            'search_removed': 'Removed search',
            'search_not_found': 'Saved search "{name}" not found.',
            'search_empty': 'No saved searches yet. Save one with `careerflow search save <name> --profession da --place kz`.',
            'search_title': 'Saved searches',
            'search_col_name': 'Name',
            'search_col_filters': 'Filters',
            'search_col_seen': 'Seen',
            'new_none': 'No new vacancies for "{name}".',
            'new_header': 'New vacancies for "{name}" ({count})',
            'new_watching': 'Watching saved searches every {sec}s (Ctrl+C to stop)...',
            'new_notify_title': 'CareerFlow: {count} new ({name})',
            'watch_min_hint': 'Minimum watch interval is {sec}s (using {sec}s).',
            # analytics: compare, skills, salaries
            'compare_need_two': 'Provide at least two distinct professions, e.g. `careerflow compare da ds de`.',
            'compare_title': 'Profession comparison',
            'compare_metric': 'Metric',
            'compare_open': 'Open vacancies',
            'compare_place_split': 'KZ / Remote',
            'compare_new_7d': 'New (7d)',
            'compare_juniors': 'Junior share',
            'compare_salary': 'Median salary / mo',
            'compare_top_skills': 'Top 5 skills',
            'compare_sources': 'Sources',
            'prof_sources': 'Sources',
            'analytics_too_few': 'too few (n={count})',
            'skills_all_market': 'All IT market',
            'skills_title': 'Top skills · {scope}',
            'skills_open_word': 'open',
            'skills_empty': 'No skill breakdown available for these filters.',
            'salaries_header': '{with_salary} of {open} postings state a salary ({pct}%)',
            'salaries_empty': 'Too few postings state a salary ({with_salary}) to compute percentiles.',
            'salaries_col_currency': 'Currency',
            'salaries_col_median': 'Median',
            'salaries_col_count': 'Postings (n)',
            # companies
            'companies_title': 'Top hiring companies · {scope}',
            'companies_empty': 'No company postings found for these filters.',
            'companies_col_company': 'Company',
            'companies_col_open': 'Open',
            'companies_col_salary': 'With salary',
            'companies_col_skills': 'Top skills',
            'companies_col_sources': 'Sources',
            'companies_sampled': 'Sampled {sampled} of {total} open postings.',
            # digest
            'digest_title': 'CareerFlow daily digest',
            'digest_market_head': 'Market today',
            'digest_market_line': '{open} open (KZ: {kz}, remote: {remote})',
            'digest_market_new': '+{count} new on {day}',
            'digest_searches_head': 'Saved searches',
            'digest_searches_empty': 'No saved searches yet. Save one with `careerflow search save <name> --profession da --place kz`.',
            'digest_search_new': '+{count} new',
            'digest_search_ready': '{ready} ready (<=1 gap)',
            'digest_search_none': '0 new',
            'digest_apps_head': 'Applications',
            'digest_apps_signed_out': 'Sign in with `careerflow login` to include stale application reminders.',
            'digest_apps_summary': '{total} tracked · {interviews} interviews · {offers} offers',
            'digest_apps_stale_head': 'Waiting >={days}d without reply:',
            'digest_apps_no_stale': 'No stale applications waiting >={days}d.',
            'digest_peek_hint': 'Read-only preview. Run `careerflow new` to inspect listings or pass `--mark-seen`.',
            'digest_marked_seen': 'Marked current saved-search results as seen.',
            'spinner_waiting': 'Waiting for {host}...',
        },
    },
    'ru': {
        'tabs': {'market': 'РЫНОК', 'juniors': 'ДЖУНИОРЫ', 'vacancies': 'ВАКАНСИИ', 'match': 'ПОДБОР', 'applications': 'ОТКЛИКИ'},
        'tabs_short': {'market': 'Рын', 'juniors': 'Джун', 'vacancies': 'Вак', 'match': 'Подб', 'applications': 'Откл'},
        'keys': {
            'market': 'Рынок', 'juniors': 'Джуниоры', 'vacancies': 'Вакансии', 'match': 'Подбор', 'applications': 'Отклики',
            'open': 'Открыть', 'track': 'В отклики', 'done': 'Готово', 'exp': '1-3 года', 'telegram': 'Telegram', 'search': 'Поиск',
            'lang': 'Язык', 'help': 'Справка', 'refresh': 'Обновить', 'quit': 'Выход',
        },
        'all_professions': 'Все профессии',
        'all_places': 'Все места', 'kz': 'КЗ', 'remote': 'Удалённо', 'junior': 'Джуниор',
        'juniors_only': 'Только джуниоры', 'plus_1_3': 'Плюс 1-3 года',
        'salary_only': 'С зарплатой', 'load_more': 'Ещё', 'clear_prof': 'Профессия: Все (p)',
        'picker_title': 'ФИЛЬТР ВАКАНСИЙ ПО ПРОФЕССИИ',
        'picker_placeholder': 'Название или сокращение (da, ml, qa, 1c)...',
        'match_vac_btn': 'Вакансии: {role} (v)',
        'match_vac_btn_default': 'Показать вакансии (v)',
        'match_btn': 'Подбор',
        'login_btn': 'Войти в CareerFlow (u)',
        'logout_btn': 'Выйти',
        'login_title': 'ВХОД В CAREERFLOW',
        'login_connecting': 'Запрашиваем одноразовый код устройства...',
        'login_prompt': 'Подтвердите этот код в браузере, чтобы подключить терминал:',
        'login_waiting': 'Ждём подтверждения в браузере...',
        'login_open_browser': 'Открыть браузер',
        'login_cancel': 'Отмена (Esc)',
        'login_unavailable': 'Вход из CLI ещё не развёрнут на этом сервере (нужен деплой PR #115 или --api-url).',
        'zones': {
            'professions': 'ПРОФЕССИИ',
            'skills': 'ТОП НАВЫКОВ',
            'sources': 'ИСТОЧНИКИ И ЗАРПЛАТЫ',
            'juniors_prof': 'ГДЕ ПРОЩЕ ВОЙТИ',
            'juniors_skills': 'НАВЫКИ ДЛЯ ДЖУНИОРОВ',
            'juniors_meta': 'ЗАРПЛАТЫ И РАБОТОДАТЕЛИ',
            'vac_detail': 'КАРТОЧКА ВАКАНСИИ',
            'match_rank': 'ПОДХОДЯЩИЕ ПРОФЕССИИ',
            'match_gap': 'ПЛАН ОБУЧЕНИЯ',
            'apps_list': 'ОТКЛИКИ',
            'apps_detail': 'КАРТОЧКА ОТКЛИКА',
        },
        'sort_date': 'Сорт.: Дата', 'sort_salary': 'Сорт.: Зарплата', 'sort_match': 'Сорт.: Навыки',
        'source_all': 'Источник: Все (s)', 'source_btn': 'Источник: {src} (s)',
        'ready_only': 'Подходят ≤1 (f)', 'ready_only_short': '≤1 (f)',
        'ready_no_skills': 'Сначала укажи навыки на вкладке Подбор или через `careerflow config --skills`.',
        'saved_btn': 'Поиски (S)',
        'saved_picker_title': 'ЗАГРУЗИТЬ СОХРАНЁННЫЙ ПОИСК',
        'saved_picker_empty': 'Сохранённых поисков пока нет. Сохрани через: careerflow search save da-kz --profession da --place kz',
        'saved_loaded_notify': 'Загружен поиск: {name}',
        'picker_hint': 'Enter: выбрать · ↑/↓: перемещение · Esc: отмена',
        'help_close_hint': 'Esc / ? — закрыть',
        'tables': {
            'market_prof': ('Профессия', 'Откр.', 'Δ'),
            'juniors_prof': ('Профессия', 'Джун', 'Откр.', 'Доля'),
            'vac': ('Вакансия', 'Компания', 'Совп.', 'Место', 'Источник'),
            'match': ('#', 'Профессия', 'Совп.', 'Шкала'),
            'apps': ('Вакансия', 'Компания', 'Статус', 'Обновлено'),
            'picker': ('Профессия', 'Откр.'),
            'saved_picker': ('Имя', 'Фильтры'),
        },
        'prof_placeholder': 'Фильтр профессий... (Esc — назад)',
        'vac_placeholder': 'Поиск по вакансиям на сервере... (Enter / Esc)',
        'match_placeholder': 'Ваши навыки через запятую... (Esc — назад)',
        'open_now': 'Открыто', 'in_kz': 'В КЗ', 'median_salary': 'Медиана / мес', 'professions': 'Профессий',
        'open_juniors': 'Для джуниоров', 'open_juniors_plus': 'Джуны + 1-3 г.',
        'one_to_three': '1-3 года на hh', 'select_role': 'выберите роль',
        'updated': 'обн. {day}', 'open_btn': 'Открыть вакансию (o)', 'track_btn': 'Добавить в отклики (a)', 'telegram_btn': 'Открыть бота в Telegram (t)',
        'apps_signed_out': 'Войдите командой `careerflow login`, чтобы видеть и вести отклики здесь.',
        'apps_empty': 'Откликов пока нет. Нажмите `a` на вакансии или запустите `careerflow apply <ссылка>`.',
        'apps_all': 'Все', 'apps_applied': 'Отклик', 'apps_interview': 'Интервью', 'apps_offer': 'Оффер', 'apps_rejected': 'Отказ', 'apps_no_response': 'Нет ответа',
        'apps_total': 'Всего', 'apps_interviews': 'Интервью', 'apps_offers': 'Офферы', 'apps_answer_rate': 'Ответы',
        'no_vacancies': 'Среди загруженных вакансий совпадений нет.',
        'match_hint': 'Введите навыки выше или выберите пресет для подбора на живых вакансиях careerflow.live.',
        'plan_summary': 'Сейчас {before} из {total} → {after} после плана · ≈ {hours} ч',
        'plan_summary_short': '{before}/{total} → {after} после плана · ≈ {hours} ч',
        'plan_impact': 'С отмеченными: доступно {after} (было {before})',
        'plan_pace_end': 'При {weekly} ч/нед план до {day}',
        'plan_fallback_order': 'Порядок сейчас недоступен, шаги показаны по группам.',
        'plan_next_step': 'СЛЕДУЮЩИЙ ШАГ · 1 из {total}',
        'plan_then': 'ДАЛЕЕ',
        'plan_learned': 'ИЗУЧЕНО',
        'plan_open_short': 'откр.',
        'plan_asked_in': 'в {pct}% вакансий',
        'plan_only_gap': 'единств. в {n}',
        'plan_hours': '≈ {h} ч',
        'plan_by_date': 'к {day}',
        'plan_no_free_course': 'Бесплатного курса пока нет: проверь официальную документацию.',
        'plan_all_done': 'Все шаги отмечены. Нажми v, чтобы открыть вакансии.',
        'plan_all_covered': 'Все ключевые навыки этой профессии уже закрыты.',
        'plan_matched': 'Есть навыки',
        'plan_done_count': '{done}/{total} готово',
        'plan_mark_done_btn': 'Отметить: {skill} (d)',
        'plan_hint_course': 'o: курс',
        'plan_hint_done': 'd: отметить · D: отмена',
        'plan_marked_notify': 'Отмечен шаг: {skill}',
        'plan_marked_impact_notify': 'Отмечено: {skill} ({before} → {after} доступных вакансий)',
        'plan_unmarked_notify': 'Снята отметка: {skill}',
        'plan_no_session': 'Запусти подбор после входа, чтобы сохранять прогресс.',
        'plan_loading': 'Считаем план обучения...',
        'help_title': 'CAREERFLOW TERMINAL · ГОРЯЧИЕ КЛАВИШИ',
        'help_body': (
            '  1..5              Вкладки: Рынок, Джуниоры, Вакансии, Подбор, Отклики\n'
            '  j / k или ↑ / ↓   Навигация по строкам таблицы\n'
            '  Enter             Выбрать профессию или запустить подбор\n'
            '  /                 Перейти в поиск / поле навыков\n'
            '  Esc               Выйти из поля ввода к таблице (или закрыть окно)\n'
            '  o                 Открыть ссылку на вакансию / профессию / курс\n'
            '  v                 Вакансии по выбранной профессии (Подбор/Рынок/Джуниоры)\n'
            '  p                 Выбрать профессию для фильтра (на вкладке Вакансии)\n'
            '  s                 Переключить источник вакансий (на вкладке Вакансии)\n'
            '  f                 Только подходящие (<=1 пробел, на вкладке Вакансии)\n'
            '  S                 Загрузить сохранённый поиск (на вкладке Вакансии)\n'
            '  a                 Добавить выбранную вакансию в отклики (Вакансии)\n'
            '  d / D             Отметить следующий шаг плана / отменить (Подбор, после входа)\n'
            '  u                 Войти в аккаунт CareerFlow (или открыть Отклики)\n'
            '  e / t             Опыт 1-3 года / Telegram-дайджест (Джуниоры)\n'
            '  l / r / ? / q     Язык / Обновить / Справка / Выход\n\n'
            'Команды CLI:\n'
            '  careerflow digest | compare | skills | salaries | companies\n'
            '  careerflow vacancies | search | new | open | apply | applications\n'
            '  careerflow market | juniors | match | roadmap | courses | login'
        ),
        'months': ('янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'),
        'cli': {
            'error': 'Ошибка',
            'id_ambiguous': 'Префикс ID "{query}" совпадает с несколькими записями; укажи больше символов.',
            'id_not_found': 'Запись с ID "{query}" не найдена.',
            'default_user': 'Пользователь CareerFlow',
            # whoami
            'whoami_not_signed_in': 'Вы не вошли в аккаунт.',
            'whoami_run_login': 'Запусти [bold #FAFAFA]careerflow login[/], чтобы подключить аккаунт.',
            'whoami_api': 'API',
            'whoami_telegram': 'Telegram',
            'whoami_linked': 'привязан',
            'whoami_not_linked': 'не привязан',
            # applications
            'apps_deleted': 'Удалено',
            'apps_updated': 'Обновлено',
            'apps_update_empty': 'Укажи хотя бы один флаг: --status, --reason или --note.',
            'apps_header': 'Отклики',
            'apps_total_lbl': 'всего',
            'apps_interviews_lbl': 'интервью',
            'apps_offers_lbl': 'офферы',
            'apps_answer_rate_lbl': 'ответы',
            'apps_empty': 'Откликов пока нет. Добавь первый командой `careerflow apply <url>`.',
            'apps_col_id': 'ID',
            'apps_col_title': 'Вакансия',
            'apps_col_company': 'Компания',
            'apps_col_status': 'Статус',
            'apps_col_note': 'Заметка / причина',
            'apps_col_updated': 'Обновлено',
            'apps_missing_rejections': 'Чаще всего не хватает при отказах:',
            'status_applied': 'отклик',
            'status_interview': 'интервью',
            'status_offer': 'оффер',
            'status_rejected': 'отказ',
            'status_no_response': 'нет ответа',
            # history
            'history_empty': 'Сохранённых подборов пока нет. Запусти `careerflow match "python, sql"`.',
            'history_title': 'История сохранённых подборов',
            'history_col_id': 'ID',
            'history_col_date': 'Дата',
            'history_col_profession': 'Профессия',
            'history_col_score': 'Совпадение',
            'history_col_done': 'Готово',
            'history_col_skills': 'Навыки',
            # roadmap
            'roadmap_empty': 'Сохранённых подборов пока нет. Сначала запусти `careerflow match "python, sql"`.',
            'roadmap_skill_missing': 'Навыка "{skill}" нет в плане для {profession}.',
            'roadmap_completed': 'выполнено',
            'roadmap_session': 'сессия',
            'roadmap_summary': '[{muted}]Сейчас доступно[/] {before} [{muted}]из[/] {total} [{muted}]вакансий, после всего плана:[/] {after} [{muted}]· осталось ≈ {hours} ч[/]',
            'roadmap_fallback': 'Порядок сейчас не удалось посчитать, шаги показаны по группам.',
            'roadmap_impact': 'С отмеченными шагами доступно {after} вакансий вместо {before}.',
            'roadmap_pace_end': '[{muted}]При темпе {weekly} ч/нед план завершится примерно[/] {day}',
            'roadmap_only_missing': 'единственный пробел в {n}',
            'roadmap_no_free_course': 'Бесплатного курса пока нет: посмотри официальную документацию или бесплатные видео.',
            'roadmap_all_done_head': 'Все шаги отмечены.',
            'roadmap_all_done_tail': 'Смотреть вакансии: careerflow vacancies',
            'roadmap_pace_val': '{weekly} ч/нед',
            'roadmap_pace_unset': 'не задан',
            'roadmap_remind_on': 'вкл',
            'roadmap_remind_off': 'выкл',
            'roadmap_settings': 'Темп: {pace} · Напоминание в Telegram по понедельникам: {reminder}',
            'roadmap_panel_title': 'План обучения',
            'roadmap_remind_hint': 'Для напоминаний нужен привязанный чат: careerflow telegram link',
            # courses
            'courses_missing_skill': 'Укажи навык, например `careerflow courses "power bi"`.',
            'courses_empty': 'Курсы по навыку "{skill}" не найдены.',
            'courses_title': 'Курсы по навыку {skill}',
            'courses_col_course': 'Курс',
            'courses_col_platform': 'Платформа',
            'courses_col_price': 'Цена',
            'courses_col_rating': 'Рейтинг',
            'price_free': 'бесплатно',
            'price_paid': 'платно',
            'price_freemium': 'частично бесплатно',
            # telegram
            'tg_link_prompt': 'Открой ссылку и нажми [bold #FAFAFA]Start[/] в Telegram (действует {mins} мин):',
            'tg_unlinked': '[bold {green}]Отвязано[/]: напоминания в Telegram отключены.',
            'tg_not_configured': 'Бот напоминаний в Telegram не настроен на этом сервере.',
            'tg_status_linked': 'Напоминания в Telegram: [bold {green}]привязаны[/]. Отключить: `careerflow telegram unlink`.',
            'tg_status_unlinked': 'Напоминания в Telegram: [{muted}]не привязаны[/]. Подключить: [bold #FAFAFA]careerflow telegram link[/].',
            # update check
            'update_available': 'Доступна новая версия: careerflow-cli {current} → {latest} (uv tool upgrade careerflow-cli)',
            # network / API errors
            'err_unreachable': 'Нет доступа к {url}. Проверь интернет-соединение или попробуй чуть позже.',
            'err_cold_start_timeout': 'Превышено время ожидания ответа от {url}. Сервер может просыпаться после холодного старта; подожди 20-30 секунд и повтори.',
            'err_cold_start_http': 'Сервер {url} запускается или временно недоступен (HTTP {status}). Подожди 20-30 секунд и повтори.',
            'err_invalid_response': 'Неожиданный ответ от {url}. Сервер может перезапускаться; попробуй снова через несколько секунд.',
            'err_rate_limit': 'Слишком много запросов. Повтори через минуту.',
            'err_auth': 'Требуется вход или токен истёк. Запусти `careerflow login`.',
            'err_cancelled': 'Отменено.',
            # vacancies / open / export / apply
            'vac_open_hint': 'Открыть: careerflow open <N> · В отклики: careerflow apply <N>',
            'vac_col_salary': 'Зарплата',
            'vac_col_age': 'Возраст',
            'vac_hide_applied_needs_login': 'Для --hide-applied сначала войди командой `careerflow login`.',
            'export_append_needs_output': 'Флаг --append требует -o / --output <путь>.',
            'export_written': 'Сохранено {added} вакансий в {path}.',
            'export_appended': 'Добавлено {added} новых вакансий в {path} (пропущено дублей: {skipped}, всего: {total}).',
            'apply_invalid_target': 'Укажи ссылку на вакансию (https://...) или номер из последнего списка (например `careerflow apply 2`).',
            'apply_tracked': 'Добавлено в отклики',
            'apply_already_tracked': 'Уже в откликах',
            'open_empty_cache': 'Список вакансий ещё не сохранён. Сначала запусти `careerflow vacancies`.',
            'open_out_of_range': 'Вакансия #{index} вне диапазона (в последнем списке было {total}).',
            'open_no_url': 'У вакансии #{index} нет ссылки.',
            'open_opened': 'Открыто',
            'vac_limit_range': 'Значение --limit должно быть от 1 до {max_limit}.',
            'vac_col_fit': 'Совп.',
            'vac_col_missing': 'Не хватает',
            'vac_top_missing': 'Чаще всего не хватает в найденных вакансиях:',
            'vac_all_skills_covered': 'В найденных вакансиях все указанные навыки закрыты.',
            'vac_no_skills_for_fit': 'Навыки для расчёта совпадения не найдены. Передай --skills "python, sql", задай их в config или войди в аккаунт.',
            'vac_missing_max_negative': '--missing-max должно быть 0 или больше.',
            # saved searches & new
            'search_saved': 'Поиск сохранён',
            'search_removed': 'Поиск удалён',
            'search_not_found': 'Сохранённый поиск "{name}" не найден.',
            'search_empty': 'Сохранённых поисков пока нет. Сохрани первый: `careerflow search save <name> --profession da --place kz`.',
            'search_title': 'Сохранённые поиски',
            'search_col_name': 'Имя',
            'search_col_filters': 'Фильтры',
            'search_col_seen': 'Просмотрено',
            'new_none': 'Новых вакансий по поиску "{name}" нет.',
            'new_header': 'Новые вакансии по поиску "{name}" ({count})',
            'new_watching': 'Отслеживаем сохранённые поиски каждые {sec} с (Ctrl+C — выход)...',
            'new_notify_title': 'CareerFlow: {count} новых ({name})',
            'watch_min_hint': 'Минимальный интервал опроса — {sec} с (используем {sec} с).',
            # analytics: compare, skills, salaries
            'compare_need_two': 'Укажи минимум две разные профессии, например `careerflow compare da ds de`.',
            'compare_title': 'Сравнение профессий',
            'compare_metric': 'Метрика',
            'compare_open': 'Открытые вакансии',
            'compare_place_split': 'КЗ / Удалённо',
            'compare_new_7d': 'Новые (7д)',
            'compare_juniors': 'Доля джунов',
            'compare_salary': 'Медианная з/п / мес',
            'compare_top_skills': 'Топ-5 навыков',
            'compare_sources': 'Источники',
            'prof_sources': 'Источники',
            'analytics_too_few': 'мало данных (n={count})',
            'skills_all_market': 'Весь IT-рынок',
            'skills_title': 'Топ навыков · {scope}',
            'skills_open_word': 'откр.',
            'skills_empty': 'По этим фильтрам нет данных по навыкам.',
            'salaries_header': 'зарплата указана в {with_salary} из {open} вакансий ({pct}%)',
            'salaries_empty': 'Слишком мало вакансий с зарплатой ({with_salary}) для расчёта перцентилей.',
            'salaries_col_currency': 'Валюта',
            'salaries_col_median': 'Медиана',
            'salaries_col_count': 'Вакансий (n)',
            # companies
            'companies_title': 'Топ работодателей · {scope}',
            'companies_empty': 'По этим фильтрам компании не найдены.',
            'companies_col_company': 'Компания',
            'companies_col_open': 'Вакансий',
            'companies_col_salary': 'С з/п',
            'companies_col_skills': 'Частые навыки',
            'companies_col_sources': 'Источники',
            'companies_sampled': 'Проанализировано {sampled} из {total} открытых вакансий.',
            # digest
            'digest_title': 'Ежедневная сводка CareerFlow',
            'digest_market_head': 'Рынок сегодня',
            'digest_market_line': '{open} открыто (КЗ: {kz}, удалённо: {remote})',
            'digest_market_new': '+{count} новых за {day}',
            'digest_searches_head': 'Сохранённые поиски',
            'digest_searches_empty': 'Сохранённых поисков пока нет. Сохрани первый: `careerflow search save <name> --profession da --place kz`.',
            'digest_search_new': '+{count} новых',
            'digest_search_ready': '{ready} подходят (<=1 пробел)',
            'digest_search_none': '0 новых',
            'digest_apps_head': 'Отклики',
            'digest_apps_signed_out': 'Войди через `careerflow login`, чтобы видеть зависшие отклики.',
            'digest_apps_summary': '{total} всего · {interviews} интервью · {offers} офферов',
            'digest_apps_stale_head': 'Без ответа >={days}д:',
            'digest_apps_no_stale': 'Зависших откликов (>{days}д без ответа) нет.',
            'digest_peek_hint': 'Только просмотр. Запусти `careerflow new` для списка или передай `--mark-seen`.',
            'digest_marked_seen': 'Текущие вакансии из поисков отмечены как просмотренные.',
            'spinner_waiting': 'Ждём ответ от {host}...',
        },
    },
    'kk': {
        'tabs': {'market': 'НАРЫҚ', 'juniors': 'ДЖУНИОРЛАР', 'vacancies': 'БОС ОРЫН', 'match': 'ІРІКТЕУ', 'applications': 'ӨТІНІМ'},
        'tabs_short': {'market': 'Нар', 'juniors': 'Джун', 'vacancies': 'Орын', 'match': 'Ірік', 'applications': 'Өтін'},
        'keys': {
            'market': 'Нарық', 'juniors': 'Джуниор', 'vacancies': 'Орындар', 'match': 'Іріктеу', 'applications': 'Өтінім',
            'open': 'Ашу', 'track': 'Тіркеу', 'done': 'Орындалды', 'exp': '1-3 жыл', 'telegram': 'Telegram', 'search': 'Іздеу',
            'lang': 'Тіл', 'help': 'Анықтама', 'refresh': 'Жаңарту', 'quit': 'Шығу',
        },
        'all_professions': 'Барлық мамандықтар',
        'all_places': 'Барлығы', 'kz': 'ҚЗ', 'remote': 'Қашықтан', 'junior': 'Джуниор',
        'juniors_only': 'Тек джуниорлар', 'plus_1_3': 'Плюс 1-3 жыл',
        'salary_only': 'Жалақымен', 'load_more': 'Тағы', 'clear_prof': 'Мамандық: Барлығы (p)',
        'picker_title': 'БОС ОРЫНДАРДЫ МАМАНДЫҚ БОЙЫНША СҮЗУ',
        'picker_placeholder': 'Атауы немесе қысқарту (da, ml, qa, 1c)...',
        'match_vac_btn': 'Бос орындар: {role} (v)',
        'match_vac_btn_default': 'Бос орындарды көру (v)',
        'match_btn': 'Іріктеу',
        'login_btn': 'CareerFlow-ға кіру (u)',
        'logout_btn': 'Шығу',
        'login_title': 'CAREERFLOW ЖҮЙЕСІНЕ КІРУ',
        'login_connecting': 'Бір реттік құрылғы коды сұралуда...',
        'login_prompt': 'Терминалды байланыстыру үшін осы кодты браузерде растаңыз:',
        'login_waiting': 'Браузерде растауды күтудеміз...',
        'login_open_browser': 'Браузерді ашу',
        'login_cancel': 'Бас тарту (Esc)',
        'login_unavailable': 'Бұл серверде CLI кіруі әлі іске қосылмаған (PR #115 деплойы немесе --api-url қажет).',
        'zones': {
            'professions': 'МАМАНДЫҚТАР',
            'skills': 'НЕГІЗГІ ДАҒДЫЛАР',
            'sources': 'ДЕРЕККӨЗДЕР МЕН ЖАЛАҚЫ',
            'juniors_prof': 'КІРУ ОҢАЙ БАҒЫТТАР',
            'juniors_skills': 'ДЖУНИОР ДАҒДЫЛАРЫ',
            'juniors_meta': 'ЖАЛАҚЫ ЖӘНЕ ЖҰМЫС БЕРУШІЛЕР',
            'vac_detail': 'БОС ОРЫН КАРТОЧКАСЫ',
            'match_rank': 'СӘЙКЕС МАМАНДЫҚТАР',
            'match_gap': 'ОҚУ ЖОСПАРЫ',
            'apps_list': 'ӨТІНІМДЕР',
            'apps_detail': 'ӨТІНІМ КАРТОЧКАСЫ',
        },
        'sort_date': 'Сұр.: Күні', 'sort_salary': 'Сұр.: Жалақы', 'sort_match': 'Сұр.: Дағды',
        'source_all': 'Дереккөз: Барлығы (s)', 'source_btn': 'Дереккөз: {src} (s)',
        'ready_only': 'Қолайлы ≤1 (f)', 'ready_only_short': '≤1 (f)',
        'ready_no_skills': 'Алдымен Іріктеу бөлімінде немесе `careerflow config --skills` арқылы дағды қосыңыз.',
        'saved_btn': 'Іздеулер (S)',
        'saved_picker_title': 'САҚТАЛҒАН ІЗДЕУДІ ЖҮКТЕУ',
        'saved_picker_empty': 'Сақталған іздеулер жоқ. Мысалы: careerflow search save da-kz --profession da --place kz',
        'saved_loaded_notify': 'Іздеу жүктелді: {name}',
        'picker_hint': 'Enter: таңдау · ↑/↓: жылжу · Esc: бас тарту',
        'help_close_hint': 'Esc / ? — жабу',
        'tables': {
            'market_prof': ('Мамандық', 'Ашық', 'Δ'),
            'juniors_prof': ('Мамандық', 'Джун', 'Ашық', 'Үлес'),
            'vac': ('Бос орын', 'Компания', 'Сәйк.', 'Орын', 'Дереккөз'),
            'match': ('#', 'Мамандық', 'Сәйк.', 'Шкала'),
            'apps': ('Бос орын', 'Компания', 'Күйі', 'Жаңартылды'),
            'picker': ('Мамандық', 'Ашық'),
            'saved_picker': ('Атауы', 'Сүзгілер'),
        },
        'prof_placeholder': 'Мамандық іздеу... (Esc — артқа)',
        'vac_placeholder': 'Серверден бос орын іздеу... (Enter / Esc)',
        'match_placeholder': 'Дағдыларыңызды үтірмен жазыңыз... (Esc — артқа)',
        'open_now': 'Ашық', 'in_kz': 'ҚЗ-да', 'median_salary': 'Медиана / ай', 'professions': 'Мамандық',
        'open_juniors': 'Джуниорларға', 'open_juniors_plus': 'Джун + 1-3 ж.',
        'one_to_three': 'hh-те 1-3 жыл', 'select_role': 'рөлді таңдаңыз',
        'updated': 'жаң. {day}', 'open_btn': 'Бос орынды ашу (o)', 'track_btn': 'Өтінімдерге қосу (a)', 'telegram_btn': 'Telegram ботты ашу (t)',
        'apps_signed_out': 'Өтінімдерді көру үшін терминалда `careerflow login` арқылы кіріңіз.',
        'apps_empty': 'Өтінімдер әзірге жоқ. Бос орында `a` басыңыз немесе `careerflow apply <сілтеме>` іске қосыңыз.',
        'apps_all': 'Барлығы', 'apps_applied': 'Жіберілді', 'apps_interview': 'Сұхбат', 'apps_offer': 'Оффер', 'apps_rejected': 'Бас тарту', 'apps_no_response': 'Жауапсыз',
        'apps_total': 'Барлығы', 'apps_interviews': 'Сұхбаттар', 'apps_offers': 'Офферлер', 'apps_answer_rate': 'Жауап үлесі',
        'no_vacancies': 'Жүктелген бос орындар ішінде сәйкестік жоқ.',
        'match_hint': 'Жоғарыда дағдыларыңызды жазыңыз немесе пресет таңдаңыз (careerflow.live).',
        'plan_summary': 'Қазір {before}/{total} → {after} жоспардан кейін · ≈ {hours} сағ',
        'plan_summary_short': '{before}/{total} → {after} жоспардан кейін · ≈ {hours} сағ',
        'plan_impact': 'Белгіленгенмен: {after} қолжетімді (бұрын {before})',
        'plan_pace_end': 'Аптасына {weekly} сағ болса, {day} дейін',
        'plan_fallback_order': 'Реті қазір есептелмеді, топтар бойынша көрсетілді.',
        'plan_next_step': 'КЕЛЕСІ ҚАДАМ · 1 / {total}',
        'plan_then': 'КЕЙІН',
        'plan_learned': 'МЕҢГЕРІЛДІ',
        'plan_open_short': 'ашық',
        'plan_asked_in': '{pct}% бос орында',
        'plan_only_gap': '{n} орында жалғыз',
        'plan_hours': '≈ {h} сағ',
        'plan_by_date': '{day} дейін',
        'plan_no_free_course': 'Тегін курс әзірге жоқ: ресми құжаттаманы қараңыз.',
        'plan_all_done': 'Барлық қадам белгіленді. Бос орындар үшін v басыңыз.',
        'plan_all_covered': 'Бұл мамандықтың негізгі дағдылары сізде бар.',
        'plan_matched': 'Бар дағдылар',
        'plan_done_count': '{done}/{total} дайын',
        'plan_mark_done_btn': 'Белгілеу: {skill} (d)',
        'plan_hint_course': 'o: курс',
        'plan_hint_done': 'd: белгілеу · D: қайтару',
        'plan_marked_notify': 'Белгіленді: {skill}',
        'plan_marked_impact_notify': 'Белгіленді: {skill} ({before} → {after} бос орын)',
        'plan_unmarked_notify': 'Белгі алынды: {skill}',
        'plan_no_session': 'Прогресті сақтау үшін кіріп, іріктеуді іске қосыңыз.',
        'plan_loading': 'Оқу жоспары есептелуде...',
        'help_title': 'CAREERFLOW TERMINAL · ПЕРНЕЛЕР',
        'help_body': (
            '  1..5              Бөлімдер: Нарық, Джуниор, Орындар, Іріктеу, Өтінім\n'
            '  j / k немесе ↑↓   Кесте жолдарымен жылжу\n'
            '  Enter             Мамандық таңдау немесе іріктеуді іске қосу\n'
            '  /                 Іздеу / дағды өрісіне өту\n'
            '  Esc               Өрістен кестеге қайту (немесе терезені жабу)\n'
            '  o                 Бос орын / мамандық / курс сілтемесін ашу\n'
            '  v                 Таңдалған мамандықтың бос орындары (Іріктеу/Нарық)\n'
            '  p                 Мамандық бойынша сүзу (Бос орындар)\n'
            '  s                 Дереккөз сүзгісін ауыстыру (Бос орындар)\n'
            '  f                 Тек қолайлы (<=1 кемшілік, Бос орындар)\n'
            '  S                 Сақталған іздеуді жүктеу (Бос орындар)\n'
            '  a                 Бос орынды өтінімдерге қосу (Бос орындар)\n'
            '  d / D             Келесі қадамды белгілеу / қайтару (Іріктеу, кірген соң)\n'
            '  u                 CareerFlow аккаунтына кіру (немесе Өтінімдер)\n'
            '  e / t             1-3 жыл тәжірибе / Telegram дайджесті (Джуниорлар)\n'
            '  l / r / ? / q     Тіл / Жаңарту / Анықтама / Шығу\n\n'
            'CLI командалары:\n'
            '  careerflow digest | compare | skills | salaries | companies\n'
            '  careerflow vacancies | search | new | open | apply | applications\n'
            '  careerflow market | juniors | match | roadmap | courses | login'
        ),
        'months': ('қаң', 'ақп', 'нау', 'сәу', 'мам', 'мау', 'шіл', 'там', 'қыр', 'қаз', 'қар', 'жел'),
        'cli': {
            'error': 'Қате',
            'id_ambiguous': '"{query}" ID префиксі бірнеше жазбаға сәйкес келеді; көбірек таңба енгізіңіз.',
            'id_not_found': '"{query}" ID бойынша жазба табылмады.',
            'default_user': 'CareerFlow пайдаланушысы',
            # whoami
            'whoami_not_signed_in': 'Аккаунтқа кірмегенсіз.',
            'whoami_run_login': 'Аккаунтты қосу үшін [bold #FAFAFA]careerflow login[/] іске қосыңыз.',
            'whoami_api': 'API',
            'whoami_telegram': 'Telegram',
            'whoami_linked': 'байланған',
            'whoami_not_linked': 'байланбаған',
            # applications
            'apps_deleted': 'Жойылды',
            'apps_updated': 'Жаңартылды',
            'apps_update_empty': 'Кемінде бір параметрді көрсетіңіз: --status, --reason немесе --note.',
            'apps_header': 'Өтінімдер',
            'apps_total_lbl': 'барлығы',
            'apps_interviews_lbl': 'сұхбаттар',
            'apps_offers_lbl': 'офферлер',
            'apps_answer_rate_lbl': 'жауап үлесі',
            'apps_empty': 'Өтінімдер әзірге жоқ. Алғашқысын `careerflow apply <url>` арқылы қосыңыз.',
            'apps_col_id': 'ID',
            'apps_col_title': 'Бос орын',
            'apps_col_company': 'Компания',
            'apps_col_status': 'Күйі',
            'apps_col_note': 'Ескертпе / себеп',
            'apps_col_updated': 'Жаңартылды',
            'apps_missing_rejections': 'Бас тартуларда жиі жетіспейтін дағдылар:',
            'status_applied': 'жіберілді',
            'status_interview': 'сұхбат',
            'status_offer': 'оффер',
            'status_rejected': 'бас тарту',
            'status_no_response': 'жауапсыз',
            # history
            'history_empty': 'Сақталған іріктеулер әзірге жоқ. `careerflow match "python, sql"` іске қосыңыз.',
            'history_title': 'Сақталған іріктеулер тарихы',
            'history_col_id': 'ID',
            'history_col_date': 'Күні',
            'history_col_profession': 'Мамандық',
            'history_col_score': 'Сәйкестік',
            'history_col_done': 'Дайын',
            'history_col_skills': 'Дағдылар',
            # roadmap
            'roadmap_empty': 'Сақталған іріктеулер әзірге жоқ. Алдымен `careerflow match "python, sql"` іске қосыңыз.',
            'roadmap_skill_missing': '"{skill}" дағдысы {profession} жоспарында жоқ.',
            'roadmap_completed': 'орындалды',
            'roadmap_session': 'сессия',
            'roadmap_summary': '[{muted}]Қазір[/] {before} [{muted}]/[/] {total} [{muted}]бос орынға өтінім бере аласыз, бүкіл жоспардан кейін:[/] {after} [{muted}]· ≈ {hours} сағ қалды[/]',
            'roadmap_fallback': 'Ретін қазір есептеу мүмкін болмады, қадамдар топтар бойынша көрсетілді.',
            'roadmap_impact': 'Белгіленген қадамдармен бұрынғы {before} орнына {after} бос орын қолжетімді.',
            'roadmap_pace_end': '[{muted}]Аптасына {weekly} сағ болса, жоспар шамамен[/] {day} [{muted}]аяқталады[/]',
            'roadmap_only_missing': '{n} орында жалғыз кемшілік',
            'roadmap_no_free_course': 'Тегін курс әзірге жоқ: ресми құжаттаманы немесе тегін бейнелерді қараңыз.',
            'roadmap_all_done_head': 'Барлық қадам белгіленді.',
            'roadmap_all_done_tail': 'Бос орындарды көру: careerflow vacancies',
            'roadmap_pace_val': 'аптасына {weekly} сағ',
            'roadmap_pace_unset': 'орнатылмаған',
            'roadmap_remind_on': 'қосулы',
            'roadmap_remind_off': 'өшірулі',
            'roadmap_settings': 'Қарқын: {pace} · Дүйсенбілік Telegram еске салғыш: {reminder}',
            'roadmap_panel_title': 'Оқу жоспары',
            'roadmap_remind_hint': 'Еске салғыш үшін чатты байланыстыру керек: careerflow telegram link',
            # courses
            'courses_missing_skill': 'Дағды атауын көрсетіңіз, мысалы `careerflow courses "power bi"`.',
            'courses_empty': '"{skill}" бойынша курстар табылмады.',
            'courses_title': '{skill} бойынша курстар',
            'courses_col_course': 'Курс',
            'courses_col_platform': 'Платформа',
            'courses_col_price': 'Бағасы',
            'courses_col_rating': 'Рейтинг',
            'price_free': 'тегін',
            'price_paid': 'ақылы',
            'price_freemium': 'жартылай тегін',
            # telegram
            'tg_link_prompt': 'Мына сілтемені ашып, Telegram-да [bold #FAFAFA]Start[/] басыңыз ({mins} мин жарамды):',
            'tg_unlinked': '[bold {green}]Ажыратылды[/]: Telegram еске салғыштары өшірілді.',
            'tg_not_configured': 'Бұл серверде Telegram еске салғыш боты бапталмаған.',
            'tg_status_linked': 'Telegram еске салғыштар: [bold {green}]байланған[/]. Өшіру: `careerflow telegram unlink`.',
            'tg_status_unlinked': 'Telegram еске салғыштар: [{muted}]байланбаған[/]. Қосу: [bold #FAFAFA]careerflow telegram link[/].',
            # update check
            'update_available': 'Жаңа нұсқа бар: careerflow-cli {current} → {latest} (uv tool upgrade careerflow-cli)',
            # network / API errors
            'err_unreachable': '{url} серверіне қосылу мүмкін болмады. Интернет байланысын тексеріңіз немесе сәлден соң қайталаңыз.',
            'err_cold_start_timeout': '{url} жауабын күту уақыты асып кетті. Сервер суық іске қосылудан оянып жатуы мүмкін; 20-30 секундтан кейін қайталаңыз.',
            'err_cold_start_http': '{url} сервері іске қосылып жатыр немесе уақытша қолжетімсіз (HTTP {status}). 20-30 секунд күтіп қайталаңыз.',
            'err_invalid_response': '{url} серверінен күтпеген жауап келді. Сервер қайта жүктеліп жатуы мүмкін; сәлден соң қайталаңыз.',
            'err_rate_limit': 'Сұраулар тым көп. Бір минуттан кейін қайталаңыз.',
            'err_auth': 'Кіру қажет немесе токен мерзімі бітті. `careerflow login` іске қосыңыз.',
            'err_cancelled': 'Тоқтатылды.',
            # vacancies / open / export / apply
            'vac_open_hint': 'Ашу: careerflow open <N> · Өтінімге қосу: careerflow apply <N>',
            'vac_col_salary': 'Жалақы',
            'vac_col_age': 'Күні',
            'vac_hide_applied_needs_login': '--hide-applied үшін алдымен `careerflow login` арқылы кіріңіз.',
            'export_append_needs_output': '--append үшін -o / --output <жол> қажет.',
            'export_written': '{added} бос орын {path} файлына сақталды.',
            'export_appended': '{path} файлына {added} жаңа бос орын қосылды ({skipped} қайталау өткізілді, барлығы: {total}).',
            'apply_invalid_target': 'Бос орын сілтемесін (https://...) немесе соңғы тізімдегі нөмірді көрсетіңіз (мысалы `careerflow apply 2`).',
            'apply_tracked': 'Өтінімдерге қосылды',
            'apply_already_tracked': 'Өтінімдерде бар',
            'open_empty_cache': 'Сақталған бос орындар тізімі жоқ. Алдымен `careerflow vacancies` іске қосыңыз.',
            'open_out_of_range': '#{index} бос орны ауқымнан тыс (соңғы тізімде {total} болды).',
            'open_no_url': '#{index} бос орнында сілтеме жоқ.',
            'open_opened': 'Ашылды',
            'vac_limit_range': '--limit мәні 1 мен {max_limit} аралығында болуы керек.',
            'vac_col_fit': 'Сәйк.',
            'vac_col_missing': 'Жетіспейді',
            'vac_top_missing': 'Табылған бос орындарда жиі жетіспейтін дағдылар:',
            'vac_all_skills_covered': 'Табылған бос орындарда барлық дағдылар бар.',
            'vac_no_skills_for_fit': 'Сәйкестікті есептеу үшін дағдылар табылмады. --skills "python, sql" беріңіз, config-ке сақтаңыз немесе кіріңіз.',
            'vac_missing_max_negative': '--missing-max 0 немесе одан үлкен болуы керек.',
            # saved searches & new
            'search_saved': 'Іздеу сақталды',
            'search_removed': 'Іздеу жойылды',
            'search_not_found': '"{name}" сақталған іздеуі табылмады.',
            'search_empty': 'Сақталған іздеулер әзірге жоқ. Мысалы: `careerflow search save <name> --profession da --place kz`.',
            'search_title': 'Сақталған іздеулер',
            'search_col_name': 'Атауы',
            'search_col_filters': 'Сүзгілер',
            'search_col_seen': 'Қаралды',
            'new_none': '"{name}" іздеуі бойынша жаңа бос орындар жоқ.',
            'new_header': '"{name}" іздеуі бойынша жаңа бос орындар ({count})',
            'new_watching': 'Сақталған іздеулерді әр {sec} с сайын тексереміз (Ctrl+C — шығу)...',
            'new_notify_title': 'CareerFlow: {count} жаңа ({name})',
            'watch_min_hint': 'Ең аз интервал — {sec} с ({sec} с қолданылады).',
            # analytics: compare, skills, salaries
            'compare_need_two': 'Кемінде екі түрлі мамандық көрсетіңіз, мысалы `careerflow compare da ds de`.',
            'compare_title': 'Мамандықтарды салыстыру',
            'compare_metric': 'Көрсеткіш',
            'compare_open': 'Ашық бос орындар',
            'compare_place_split': 'ҚЗ / Қашықтан',
            'compare_new_7d': 'Жаңа (7 күн)',
            'compare_juniors': 'Джуниор үлесі',
            'compare_salary': 'Медиана жалақы / ай',
            'compare_top_skills': 'Топ-5 дағды',
            'compare_sources': 'Дереккөздер',
            'prof_sources': 'Дереккөздер',
            'analytics_too_few': 'дерек аз (n={count})',
            'skills_all_market': 'Бүкіл IT нарығы',
            'skills_title': 'Негізгі дағдылар · {scope}',
            'skills_open_word': 'ашық',
            'skills_empty': 'Бұл сүзгілер бойынша дағды деректері жоқ.',
            'salaries_header': '{open} бос орынның {with_salary}-де жалақы көрсетілген ({pct}%)',
            'salaries_empty': 'Перцентильдерді есептеу үшін жалақысы бар бос орындар тым аз ({with_salary}).',
            'salaries_col_currency': 'Валюта',
            'salaries_col_median': 'Медиана',
            'salaries_col_count': 'Бос орын (n)',
            # companies
            'companies_title': 'Белсенді жұмыс берушілер · {scope}',
            'companies_empty': 'Бұл сүзгілер бойынша компаниялар табылмады.',
            'companies_col_company': 'Компания',
            'companies_col_open': 'Ашық',
            'companies_col_salary': 'Жалақымен',
            'companies_col_skills': 'Негізгі дағдылар',
            'companies_col_sources': 'Дереккөздер',
            'companies_sampled': '{total} ашық бос орынның {sampled}-і талданды.',
            # digest
            'digest_title': 'CareerFlow күнделікті шолуы',
            'digest_market_head': 'Нарық бүгін',
            'digest_market_line': '{open} ашық (ҚЗ: {kz}, қашықтан: {remote})',
            'digest_market_new': '{day} күні +{count} жаңа',
            'digest_searches_head': 'Сақталған іздеулер',
            'digest_searches_empty': 'Сақталған іздеулер әзірге жоқ. Мысалы: `careerflow search save <name> --profession da --place kz`.',
            'digest_search_new': '+{count} жаңа',
            'digest_search_ready': '{ready} қолайлы (<=1 кемшілік)',
            'digest_search_none': '0 жаңа',
            'digest_apps_head': 'Өтінімдер',
            'digest_apps_signed_out': 'Күтіп тұрған өтінімдерді көру үшін `careerflow login` арқылы кіріңіз.',
            'digest_apps_summary': '{total} барлығы · {interviews} сұхбат · {offers} оффер',
            'digest_apps_stale_head': '{days} күннен астам жауапсыз:',
            'digest_apps_no_stale': '{days} күннен астам жауапсыз өтінімдер жоқ.',
            'digest_peek_hint': 'Тек қарау режимі. Тізім үшін `careerflow new` немесе `--mark-seen` қолданыңыз.',
            'digest_marked_seen': 'Ағымдағы бос орындар қаралды деп белгіленді.',
            'spinner_waiting': '{host} жауабын күтудеміз...',
        },
    },
}


def tr(lang: str) -> dict[str, object]:
    return TEXT.get(lang, TEXT['en'])


def tr_cli(lang: str) -> dict[str, str]:
    cli = tr(lang)['cli']
    assert isinstance(cli, dict)
    return cli


def fmt_app_status(status: str, lang: str = 'en') -> str:
    return tr_cli(lang).get(f'status_{status}', status)


def fmt_course_price(price: str | None, lang: str = 'en') -> str:
    if not price:
        return '—'
    return tr_cli(lang).get(f'price_{price.lower()}', price)


def format_api_error(error: Exception, lang: str = 'en', *, default_url: str = 'https://careerflow.live') -> str:
    """Return a clean user-facing message for ApiError or httpx.HTTPError in `lang`."""
    cli = tr_cli(lang)
    kind = getattr(error, 'kind', None)
    url = getattr(error, 'base_url', '') or default_url
    status = getattr(error, 'status_code', None)
    if kind == 'unreachable':
        return cli['err_unreachable'].format(url=url)
    if kind == 'cold_start_timeout':
        return cli['err_cold_start_timeout'].format(url=url)
    if kind == 'cold_start_http':
        return cli['err_cold_start_http'].format(url=url, status=status or 503)
    if kind == 'invalid_response':
        return cli['err_invalid_response'].format(url=url)
    if kind == 'rate_limit':
        return cli['err_rate_limit']
    if kind == 'auth':
        return cli['err_auth']
    return str(error)


def fmt_vacancies_gain(count: int, lang: str = 'en') -> str:
    if lang == 'ru':
        mod100 = abs(count) % 100
        mod10 = abs(count) % 10
        if 11 <= mod100 <= 14:
            word = 'вакансий'
        elif mod10 == 1:
            word = 'вакансия'
        elif 2 <= mod10 <= 4:
            word = 'вакансии'
        else:
            word = 'вакансий'
        return f'+{count} {word}'
    if lang == 'kk':
        return f'+{count} бос орын'
    word = 'vacancy' if count == 1 else 'vacancies'
    return f'+{count} {word}'


def fmt_short_day(iso_day: str | None, lang: str = 'en') -> str:
    if not iso_day:
        return ''
    try:
        parsed = date.fromisoformat(iso_day[:10])
    except ValueError:
        return iso_day
    months = tr(lang)['months']
    assert isinstance(months, tuple)
    return f'{parsed.day} {months[parsed.month - 1]}'
