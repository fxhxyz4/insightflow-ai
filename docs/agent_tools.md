# Як агент обирає інструменти

Документ пояснює, звідки мовна модель знає про інструменти, як її текст
перетворюється на виклик Python-функції і що показали заміри: чи справді модель
розуміє, який інструмент потрібен для якого запиту.

Код: `src/agent.py` (цикл ReAct), `src/tools.py` (інструменти),
`eval/eval_agent.py` (оцінка). Сирі результати: `eval/results/agent_phi.json`,
`eval/results/agent_qwen3.json`.

## 1. Звідки модель знає про інструменти

Модель не має жодного вбудованого знання про нашу базу. Усе, що вона знає,
передається в системному промпті (`SYSTEM_TEMPLATE` у `src/agent.py`):

- сьогоднішня дата і перелік категорій;
- правило "не вигадуй новин, спирайся лише на Observation";
- правило "на привітання й балачки відповідай без інструментів";
- опис чотирьох інструментів з прикладами (`DESCRIPTIONS` у `src/tools.py`);
- формат відповіді Thought / Action / Observation / Final Answer.

Опис інструментів, який бачить модель:

```
- list_categories(): how many news are available per category
- get_articles(category): headlines of the latest news in a category; optionally with a date: get_articles(category, YYYY-MM-DD)
- search_news(keywords): find news by keywords (any category)
- build_digest(category): short digest (headlines + summaries) of the latest news in a category; optional date like get_articles
Examples: build_digest(economics)   get_articles(design)   get_articles(world, 2026-11-07)   search_news(Israel)   list_categories()
```

Тобто вибір інструмента - це не навчання і не правила в коді, а розуміння
моделлю опису природною мовою: "заголовки" ▶ `get_articles`, "зведення" ▶
`build_digest`, "знайди про X" ▶ `search_news`.

## 2. Як текст моделі стає викликом функції

```
Користувач ▶ модель пише:  Thought: ...
                            Action: build_digest(programming)
                                    |  генерація зупиняється на "Observation:"
                                    ▼
              agent.py: регулярний вираз Action:\s*(\w+)\((.*)\)
                        ▶ name = "build_digest", arg = "programming"
                                    ▼
              tools.py: Toolbox.build_digest("programming") ▶ SQL до data/news.db
                                    ▼
              результат додається в діалог як "Observation: ..."
                                    ▼
модель читає Observation ▶ або наступний Action, або Final Answer
```

Модель нічого не виконує сама: вона лише пише текстом, який інструмент
хоче викликати. Функцію запускає Python, факти беруться з бази.

### Захист від помилок малої моделі

| Що може піти не так                     | Що робить код                                                                                               |
| --------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| модель сама "вигадує" Observation       | генерація зупиняється на стоп-послідовності `Observation:`                                                  |
| аргумент у формі `category=economics`   | префікс `name=` відкидається (`parse_action`)                                                               |
| неіснуюча категорія (`sport`)           | інструмент повертає `ERROR: unknown category ... Use one of: ...`, модель виправляється на наступному кроці |
| відповідь без Action і без Final Answer | одне повторне нагадування про формат                                                                        |
| нескінченний цикл                       | ліміт 6 кроків; після нього повертається останній текст моделі                                              |
| SQL-ін'єкція через запит                | слова пошуку передаються параметрами `?`, агент лише читає базу                                             |

## 3. Як перевіряється, що модель обрала правильно

15 контрольних запитів (`eval/agent_queries.json`) трьох типів, англійською
та українською:

- **digest** (6) - "дай зведення / зроби дайджест";
- **headlines** (6) - "покажи заголовки / що нового";
- **search** (3) - "знайди новини про X".

Для кожного запиту `eval/eval_agent.py` рахує:

- `tool_ok` - чи викликав агент інструмент з правильною категорією
  (для search - з правильним ключовим словом);
- `grounded` - чи є у відповіді щонайменше 2 реальні заголовки з бази;
- `finished` - чи дійшов агент до `Final Answer`.

Запит зараховано, якщо виконано всі три умови. Для контролю ті самі
запити ставляться тій самій моделі без інструментів.

## 4. Що показали заміри (прогін 01.12.2026)

| #   | Запит                                             | Тип       | Phi-4-mini                                                                         | Qwen3-4B                                       |
| --- | ------------------------------------------------- | --------- | ---------------------------------------------------------------------------------- | ---------------------------------------------- |
| 1   | Give me a summary of today's economics news.      | digest    | `build_digest(economics)` - ok                                                     | `build_digest(economics, 2026-12-01)` - ok     |
| 2   | Дай зведення новин з програмування за сьогодні.   | digest    | `build_digest(programming)` - ok                                                   | `build_digest(programming, 2026-12-01)` - ok   |
| 3   | Summarize the latest design news for me.          | digest    | `build_digest(design)` - ok                                                        | `build_digest(design)` - ok                    |
| 4   | Зроби дайджест по маркетингу.                     | digest    | `build_digest(marketing)` - ok                                                     | `build_digest(marketing)` - fail (не завершив) |
| 5   | What happened in science today? Give me a digest. | digest    | `build_digest(science)` - ok                                                       | `build_digest(science)` - ok                   |
| 6   | Дай зведення світових новин за сьогодні.          | digest    | `build_digest(world)` - ok                                                         | `build_digest(world, 2026-12-01)` - ok         |
| 7   | What are the latest headlines in economics?       | headlines | `get_articles(economics)` - ok                                                     | `get_articles(economics)` - ok                 |
| 8   | Що нового в програмуванні? Покажи заголовки.      | headlines | `get_articles(programming)` - ok                                                   | `get_articles(programming)` - ok               |
| 9   | List the newest design headlines.                 | headlines | `get_articles(design)` - ok                                                        | `get_articles(design, 2026-12-01)` - ok        |
| 10  | Які свіжі новини з маркетингу?                    | headlines | `get_articles(marketing)`, далі 5 x `build_digest(marketing)` - fail (не завершив) | `get_articles(marketing, 2026-12-01)` - ok     |
| 11  | Show me today's science headlines.                | headlines | `get_articles(science, 2026-12-01)` - ok                                           | `get_articles(science, 2026-12-01)` - ok       |
| 12  | What are the main world news right now?           | headlines | `get_articles(world)` - ok                                                         | `get_articles(world)` - ok                     |
| 13  | Find news about Trump.                            | search    | `search_news(Trump)` - ok                                                          | `search_news(Trump)` - ok                      |
| 14  | Find news about Israel.                           | search    | `search_news(Israel)` - ok                                                         | `search_news(Israel)` - ok                     |
| 15  | Find news about Amazon.                           | search    | `search_news(Amazon)` - ok                                                         | `search_news(Amazon)` - ok                     |

Підсумок (`eval/results/summary_agent.csv`):

| Модель     | Правильний інструмент | Успіх агента | Успіх без інструментів | с/запит |
| ---------- | --------------------- | ------------ | ---------------------- | ------- |
| Phi-4-mini | 15/15                 | 14/15        | 0/15                   | 90,5    |
| Qwen3-4B   | 15/15                 | 14/15        | 0/15                   | 152,6   |

### Висновки з таблиці

1. **Модель розрізняє інструменти за змістом запиту.** У всіх 30 прогонах
   перший виклик - саме той інструмент, якого очікує тип запиту:
   "summary / digest / зведення / дайджест" ▶ `build_digest`,
   "headlines / заголовки / що нового" ▶ `get_articles`,
   "find / знайди" ▶ `search_news`. Оцінка `tool_ok` допускає будь-який з
   `build_digest` і `get_articles` для запитів про категорію, але моделі
   жодного разу їх не сплутали.
2. **Категорія визначається з будь-якої мови і формулювання:** "програмування",
   "світових новин", "маркетингу" ▶ `programming`, `world`, `marketing`.
3. **Дата.** Qwen3 частіше підставляє сьогоднішню дату, коли в запиті є
   "today / за сьогодні" (5 разів); Phi-4-mini - лише раз (№ 11). Обидва
   варіанти коректні: без дати інструмент повертає найновіші новини.
4. **Без інструментів - 0/15.** Модель або відмовляє ("I can't browse the
   internet"), або вигадує: Phi-4-mini на запит № 2 без інструментів
   написала "зведення" з датою 2023-04-01 про Python 3.11.
5. **Обидві невдачі - не вибір інструмента, а незавершення.** Інструмент
   викликано правильно, але відповідь не сформовано за 6 кроків:
   Phi-4-mini (№ 10) після `get_articles` п'ять разів поспіль викликала
   `build_digest`, намагаючись "догрузити ще"; Qwen3 (№ 4) надто довго
   міркувала в блоці `<think>`. Обидва запити - про маркетинг, де стрічки
   (HubSpot, Neil Patel, SEJ) публікують довгі статті-посібники.

## 5. Живі діалоги (`python -m src.chat --trace`, Phi-4-mini, 03.12.2026)

Нижче - реальні трасування після свіжого збору новин за 03.12.2026 (вивід
інструментів у трасуванні обрізано для читабельності; модель отримує його повністю).

### 5.1 "Скільки новин у кожній категорії?" ▶ `list_categories`

```
Thought: I need to find out the number of news articles available in each category.
Action: list_categories()
[інструмент] list_categories('') -> programming: 272 news
economics: 231 news / design: 171 news / marketing: 128 news / science: 395 news / world: 315 news
Thought: I have obtained the number of news articles available in each category.
Final Answer: There are 272 news articles in programming, 231 in economics, 171 in design,
128 in marketing, 395 in science, and 315 in world.
[3 кроків, 26.21 с]
```

Питання про кількість - модель обрала єдиний інструмент, що рахує, і переказала
числа без змін.

### 5.2 "Покажи останні заголовки з економіки" ▶ `get_articles(economics)`

```
Thought: I need to retrieve the latest headlines from the economics category.
Action: get_articles(economics)
[інструмент] get_articles('economics') -> - Unusual Orders Help Used Booksellers Stay Afloat,
  Raising Questions About A.I. Model Training (NYT Business, 2026-12-03) ...
Final Answer: Here are the latest headlines from the economics category:
1. Unusual Orders Help Used Booksellers Stay Afloat, ... (NYT Business, 2026-12-03)
...
7. Petrol prices fall 16p in November in biggest monthly drop on record (BBC Business, 2026-12-03)
[3 кроків, 67.14 с]
```

"Заголовки" ▶ `get_articles`, а не `build_digest`; "економіки" ▶ `economics`.
У відповіді 8 заголовків, і всі вони є у відповіді інструмента.

### 5.3 "Знайди новини про Amazon" ▶ `search_news(Amazon)`

```
Thought: I need to find the latest news articles related to Amazon.
Action: search_news(Amazon)
[інструмент] search_news('Amazon') -> - Cocoa agroforestry systems store 20% more carbon
  in the soil, study finds (Phys.org, 2026-12-03, science)
- Amazon, Anthropic, Google and Others Urge Encryption Updates Over AI Concerns (NYT Business, ...)
...
Final Answer: Here are some of the latest news articles related to Amazon:
1. Amazon has broken its own record for the largest launch contract in history (Ars Technica, ...)
2. Amazon agrees to stop dumping hazardous waste in California, pay $20M in fines (Ars Technica, ...)
3. Amazon is shutting down its Kindle e-book store in India (TechCrunch, ...)
4. Amazon takes another shot at productivity software, this time with AI agents (Ars Technica, ...)
Please note that the other articles mentioned are not directly related to Amazon.
[3 кроків, 63.08 с]
```

Цікавий випадок: пошук за словом знайшов і статтю про какао (у тексті згадується
амазонський ліс). Модель сама відфільтрувала нерелевантне і прямо про це сказала -
тобто вона не просто копіює Observation, а оцінює його.

### 5.4 "Зроби дайджест з дизайну" ▶ `build_digest(design)`

```
Thought: I need to create a digest of the latest news in the design category.
Action: build_digest(design)
[інструмент] build_digest('design') -> ## design (8)
1. **Parametric Camper Van Cabinetry in the Browser: ...** (DEV.to, 2026-12-03)
...
Thought: I have received the digest for the design category with four articles.
Final Answer: Here is a digest of the latest news in the design category:
1. **Parametric Camper Van Cabinetry in the Browser ...** (DEV.to, 2026-12-03) ... [Read more](...)
2. **Hanh Nguyen and Simon Sun design home in Vietnam ...** (Dezeen, 2026-12-03) ...
3. **Meet Tiantian Xu, Sou Fujimoto's pick ...** (Dezeen, 2026-12-03) ...
4. **Magnus Ström unveils pre-designed plans ...** (Dezeen, 2026-12-03)
   Magnus Ström
[3 кроків, 128.84 с]
```

"Дайджест" ▶ `build_digest`. Але видно недолік інструмента: дайджест містить
8 новин, а `build_digest` обрізає свій вивід до 1800 символів, тому модель
отримала лише 4 новини, і четверта обірвана на півслові ("Magnus Ström"). Модель
чесно переказала те, що отримала, нічого не дописавши.

### Що видно з живих діалогів

| Запит                                | Інструмент                | Кроків | Час   |
| ------------------------------------ | ------------------------- | ------ | ----- |
| Скільки новин у кожній категорії?    | `list_categories()`       | 3      | 26 с  |
| Покажи останні заголовки з економіки | `get_articles(economics)` | 3      | 67 с  |
| Знайди новини про Amazon             | `search_news(Amazon)`     | 3      | 63 с  |
| Зроби дайджест з дизайну             | `build_digest(design)`    | 3      | 129 с |

- Кожен з чотирьох інструментів обрано з першого кроку, без жодної помилки
  формату; запити українською.
- Модель пояснює вибір у Thought до виклику, тож логіку видно явно.
- **Мова відповіді.** Промпт вимагає відповідати мовою питання, але на всі чотири
  українські питання модель відповіла англійською (новини в базі англомовні).
  Мала модель не завжди виконує це правило.
- **Обрізання дайджесту** до 1800 символів зменшує кількість новин у відповіді.

<!-- Можна додати пограничні запити: "що нового в спорті?", "привіт", "знайди новини про Ізраїль". -->

## 6. Як відтворити

```zsh
python -m src.ingest --restore                   # база зі знімка, з категоріями
python -m eval.eval_agent --models phi qwen3     # 15 запитів x 2 моделі, ~1 год на CPU
python -m eval.make_tables                       # таблиці 3 і 4 у docs/results_tables_ua.md
python -m src.chat --trace                       # ручна перевірка, видно кожен крок
```

## 7. Обмеження

- Розбір виклику - регулярний вираз по вільному тексту, а не строгий JSON
  (function calling). На інших формулюваннях мала модель може порушити формат.
- `grounded` перевіряє, що реальні заголовки у відповіді **є**, але не ловить
  випадок, коли агент до реальних новин **додав** вигадану.
- 15 шаблонних запитів - мала вибірка; на незвичних питаннях результат може
  бути гіршим.
- Мала модель не завжди відповідає мовою питання (див. розділ 5): на українські
  запити відповідь була англійською.
- `build_digest` обрізає вивід до 1800 символів, тому в дайджест потрапляє менше
  новин, ніж знайдено, а остання може бути обірвана.
- Можливі доробки: при вичерпанні ліміту кроків повертати користувачу результат
  останнього виклику інструмента (усунуло б обидві невдачі в оцінці);
  у `build_digest` скорочувати опис кожної новини замість жорсткого обрізання
  всього тексту.
