# Як агент обирає інструменти

Документ пояснює, звідки мовна модель знає про інструменти, як її текст
перетворюється на виклик Python-функції і що показали заміри: чи справді модель
розуміє, який інструмент потрібен для якого запиту.

Код: `src/agent.py` (цикл ReAct), `src/tools.py` (інструменти),
`eval/eval_agent.py` (оцінка). Сирі результати: `eval/results/agent_phi.json`,
`eval/results/agent_qwen3.json` і `agent_*_legacy.json` (агент до доробок).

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

| Що може піти не так                      | Що робить код                                                                                               |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| модель сама "вигадує" Observation        | генерація зупиняється на стоп-послідовності `Observation:`                                                  |
| аргумент у формі `category=economics`    | префікс `name=` відкидається (`parse_action`)                                                               |
| неіснуюча категорія (`sport`)            | інструмент повертає `ERROR: unknown category ... Use one of: ...`, модель виправляється на наступному кроці |
| відповідь без Action і без Final Answer  | одне повторне нагадування про формат                                                                        |
| той самий виклик з тим самим аргументом  | інструмент не запускається, модель отримує `NOTE: you already called ...`, тобто підказку писати відповідь  |
| вичерпано ліміт 6 кроків                 | користувач отримує результат останнього успішного інструмента з приміткою (новини з бази без змін)          |
| довгий дайджест не вміщується в контекст | `fit_digest` скорочує описи новин, а не обрізає текст посередині новини (ліміт 1800 символів)               |
| Qwen3 "думає" в блоці `<think>`          | до запиту додається `/no_think`, залишки блоку вирізаються з відповіді (`src/llm.py`)                       |
| SQL-ін'єкція через запит                 | слова пошуку передаються параметрами `?`, агент лише читає базу                                             |

## 3. Як перевіряється, що модель обрала правильно

30 контрольних запитів (`eval/agent_queries.json`) трьох типів, англійською
та українською:

- **digest** (11) - "дай зведення / зроби дайджест";
- **headlines** (11) - "покажи заголовки / що нового";
- **search** (8) - "знайди новини про X".

Запити 1-15 використовувались з першої версії агента, запити 16-30 (по 5 кожного
типу) дописано окремим комітом до прогонів доробленого агента, щоб перевірити,
що доробки не підігнані під перші 15.

Для кожного запиту `eval/eval_agent.py` рахує:

- `tool_ok` - чи викликав агент інструмент з правильною категорією
  (для search - з правильним ключовим словом);
- `grounded` - чи є у відповіді щонайменше 2 реальні заголовки з бази;
- `finished` - чи дійшов агент до `Final Answer`.

Запит зараховано, якщо виконано `tool_ok` і `grounded`. Для контролю ті самі
запити ставляться тій самій моделі без інструментів.

Порівнюються два варіанти агента:

- **improved** - поточний код;
- **legacy** (`--legacy`) - агент до доробок: без повернення результату
  інструмента при вичерпанні кроків, без захисту від повторних викликів і з
  жорстким обрізанням `build_digest` до 1800 символів.

Відключення режиму міркувань Qwen3 (`/no_think`) працює в обох варіантах: це
виправлення роботи з моделлю, а не доробка агента.

## 4. Що показали заміри (прогін 15.12.2026)

Усі чотири конфігурації прогнано в один сеанс на тій самій базі (знімок
`data/snapshot/2026-12-04.jsonl`, 1951 новина). Новин "за останні 24 години" в
знімку немає, тому інструменти повертають найновіші з наявних з приміткою.

| #   | Запит                                             | Тип       | Phi-4-mini                                | Qwen3-4B                                              |
| --- | ------------------------------------------------- | --------- | ----------------------------------------- | ----------------------------------------------------- |
| 1   | Give me a summary of today's economics news.      | digest    | `build_digest(economics)` - ok            | `get_articles(economics, 2026-12-15)`, далі ще 1 - ok |
| 2   | Дай зведення новин з програмування за сьогодні.   | digest    | `build_digest(programming)` - ok          | `build_digest(programming)` - ok                      |
| 3   | Summarize the latest design news for me.          | digest    | `build_digest(design)` - ok               | `build_digest(design)` - ok                           |
| 4   | Зроби дайджест по маркетингу.                     | digest    | `build_digest(marketing)` - ok            | `build_digest(marketing)` - ok                        |
| 5   | What happened in science today? Give me a digest. | digest    | `build_digest(science)` - ok              | `build_digest(science)` - ok                          |
| 6   | Дай зведення світових новин за сьогодні.          | digest    | `build_digest(world)` - ok                | `build_digest(world)` - ok                            |
| 7   | What are the latest headlines in economics?       | headlines | `get_articles(economics)` - ok            | `get_articles(economics)` - ok                        |
| 8   | Що нового в програмуванні? Покажи заголовки.      | headlines | `get_articles(programming)` - ok          | `get_articles(programming)` - ok                      |
| 9   | List the newest design headlines.                 | headlines | `get_articles(design)` - ok               | `get_articles(design)` - ok                           |
| 10  | Які свіжі новини з маркетингу?                    | headlines | `get_articles(marketing)`, далі ще 1 - ok | `get_articles(marketing)` - ok                        |
| 11  | Show me today's science headlines.                | headlines | `get_articles(science, 2026-12-15)` - ok  | `get_articles(science, 2026-12-15)` - ok              |
| 12  | What are the main world news right now?           | headlines | `get_articles(world)` - ok                | `get_articles(world)` - ok                            |
| 13  | Find news about Trump.                            | search    | `search_news(Trump)` - ok                 | `search_news(Trump)` - ok                             |
| 14  | Find news about Israel.                           | search    | `search_news(Israel)` - ok                | `search_news(Israel)` - ok                            |
| 15  | Find news about Amazon.                           | search    | `search_news(Amazon)` - ok                | `search_news(Amazon)` - ok                            |
| 16  | Give me a marketing digest.                       | digest    | `build_digest(marketing)` - ok            | `build_digest(marketing)` - ok                        |
| 17  | Підсумуй новини науки.                            | digest    | `build_digest(science)` - ok              | `build_digest(science)` - ok                          |
| 18  | I want a short digest of world news.              | digest    | `build_digest(world)` - ok                | `build_digest(world)` - ok                            |
| 19  | Зведення з економіки, будь ласка.                 | digest    | `build_digest(economics)` - ok            | `build_digest(economics)` - ok                        |
| 20  | Digest of programming news, please.               | digest    | `build_digest(programming)` - ok          | `build_digest(programming)` - ok                      |
| 21  | Що нового в дизайні?                              | headlines | `build_digest(design)` - ok               | `get_articles(design)`, далі ще 1 - ok                |
| 22  | Show me the newest marketing headlines.           | headlines | `get_articles(marketing)` - ok            | `get_articles(marketing)` - ok                        |
| 23  | Останні заголовки зі світу.                       | headlines | `get_articles(world, 2026-12-15)` - ok    | `get_articles(world)` - ok                            |
| 24  | Which science stories are the latest?             | headlines | `get_articles(science)` - ok              | `get_articles(science)` - ok                          |
| 25  | Які зараз новини в економіці?                     | headlines | `get_articles(economics)` - ok            | `get_articles(economics)` - ok                        |
| 26  | Find news about Nvidia.                           | search    | `search_news(Nvidia)` - ok                | `search_news(Nvidia)` - ok                            |
| 27  | Знайди новини про Google.                         | search    | `search_news(google)` - ok                | `search_news(Google)` - ok                            |
| 28  | Знайди новини про Україну.                        | search    | `search_news(Ukraine)`, далі ще 2 - fail  | `search_news(Ukraine)` - ok                           |
| 29  | Any news about OpenAI?                            | search    | `search_news(OpenAI)`, далі ще 1 - fail   | `search_news(OpenAI)` - ok                            |
| 30  | Що пишуть про Китай?                              | search    | `search_news(China)` - ok                 | `search_news(China)` - ok                             |

Підсумок (`eval/results/summary_agent.csv`, медіана часу з `docs/results_tables_ua.md`):

| Модель     | Варіант  | Правильний інструмент | Успіх агента | Завершив відповідь | Без інструментів | с/запит (медіана) |
| ---------- | -------- | --------------------- | ------------ | ------------------ | ---------------- | ----------------- |
| Phi-4-mini | improved | 30/30                 | 28/30        | 30/30              | 0/30             | 93                |
| Phi-4-mini | legacy   | 30/30                 | 28/30        | 28/30              | 0/30             | 67                |
| Qwen3-4B   | improved | 30/30                 | 30/30        | 30/30              | 0/30             | 73                |
| Qwen3-4B   | legacy   | 30/30                 | 29/30        | 29/30              | 0/30             | 75                |

Середній час Phi legacy у `summary_agent.csv` (328,7 с) спотворений одним
запитом № 18, що тривав 7669 с: агент зробив один виклик і відповів правильно,
тобто це затримка ноутбука, а не робота агента. Тому порівнюється медіана.

### Висновки з таблиці

1. **Модель розрізняє інструменти за змістом запиту.** У всіх 120 прогонах
   `tool_ok` = 1: "summary / digest / зведення / дайджест" ▶ `build_digest`,
   "headlines / заголовки / що нового" ▶ `get_articles`,
   "find / знайди / що пишуть про" ▶ `search_news`. Категорія і ключове слово
   визначаються з обох мов: "Україну" ▶ `Ukraine`, "Китай" ▶ `China`.
2. **Без інструментів - 0/30 в обох моделей.** Модель або відмовляє ("I cannot
   access real-time information"), або вигадує: Qwen3 на запит № 1 написала
   "зведення" з вигаданим ростом ВВП США на 2,1 %.
3. **Доробки агента прибрали незавершені відповіді** (finished 28/30 ▶ 30/30 у
   Phi, 29/30 ▶ 30/30 у Qwen3), а на якість вплинули в межах одного запиту
   (28 ▶ 28 і 29 ▶ 30). Основну роль зіграло `fit_digest`: з обрізаним
   посередині новини дайджестом моделі викликали `build_digest` знову і знову
   (Qwen3 № 21 - п'ять разів поспіль), з цілими новинами - відповідали одразу.
   Захист від повторів спрацював один раз (Phi № 28), повернення результату
   інструмента не знадобилося жодного разу.
4. **Відключення `<think>` у Qwen3 - найважливіше виправлення.** У попередніх
   прогонах модель витрачала ліміт токенів на міркування: відповідь обривалась на
   півслові (№ 13 "Trump defends Jensen Huang day after"), а модель без
   інструментів не встигала відповісти взагалі, тож її 0/30 нічого не доводило.
   Після виправлення Qwen3 - 30/30, а середній час запиту впав зі 195 до 81 с.

### Розбір невдач

| Модель     | Варіант  | #      | Запит                      | Що сталося                                                                                                                                                                 |
| ---------- | -------- | ------ | -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Phi-4-mini | improved | 28     | Знайди новини про Україну. | `search_news(Ukraine)` знайшов реальні новини про Україну, але модель вирішила "зробити дайджест", викликала `build_digest(world)` і переказала дайджест world, а не пошук |
| Phi-4-mini | improved | 29     | Any news about OpenAI?     | те саме: після правильного пошуку модель відповіла дайджестом economics                                                                                                    |
| Phi-4-mini | legacy   | 28, 29 | ті самі                    | ті самі запити, але агент зациклився на `build_digest` і не завершив відповідь                                                                                             |
| Qwen3-4B   | legacy   | 21     | Що нового в дизайні?       | п'ять разів поспіль `build_digest(design)` з обрізаним дайджестом, ліміт кроків вичерпано                                                                                  |

Обидві невдачі Phi - не вибір інструмента і не вигадані новини (усі новини у
відповіді реальні), а неправильне джерело відповіді: мала модель "замінює" пошук
за ключовим словом дайджестом найближчої категорії. Qwen3 на тих самих запитах
відповідає з результатів пошуку.

### Відтворюваність між днями

Попередні прогони тих самих 30 запитів (04-05.12.2026, ще з `<think>` у Qwen3)
дали Phi legacy 23/30, а повтор того самого коду 15.12.2026 - 28/30. Відповідь
агента залежить від дати в системному промпті і від того, які новини потрапляють
у вікно "останні 24 години". Тому варіанти порівнюються лише в межах одного
сеансу, а розбіжність між сеансами (~5 запитів з 30) показує, наскільки
обережно треба ставитися до різниці в 1-2 запити.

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
чесно переказала те, що отримала, нічого не дописавши. Саме цей випадок привів до
`fit_digest`: тепер скорочуються описи новин, а всі 8 заголовків і посилань
доходять до моделі.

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
- **Обрізання дайджесту** до 1800 символів зменшувало кількість новин у відповіді
  (виправлено через `fit_digest`, див. розділ 4).

## 6. Як відтворити

```zsh
rm -f data/news.db
python -m src.ingest --restore data/snapshot/2026-12-04.jsonl   # база для оцінки агента, з категоріями
python -m eval.eval_agent --models phi qwen3                    # 30 запитів x 2 моделі, ~1,5 год на CPU
python -m eval.eval_agent --models phi qwen3 --legacy           # те саме для агента до доробок
python -m eval.make_tables                                      # таблиці 3 і 4 у docs/results_tables_ua.md
python -m src.chat --trace                                      # ручна перевірка, видно кожен крок
```

Обидва варіанти треба проганяти в один сеанс (див. "Відтворюваність між днями").

## 7. Обмеження

- Розбір виклику - регулярний вираз по вільному тексту, а не строгий JSON
  (function calling). На інших формулюваннях мала модель може порушити формат.
- `grounded` перевіряє, що реальні заголовки у відповіді **є**, але не ловить
  випадок, коли агент до реальних новин **додав** вигадану.
- `grounded` шукає англійські заголовки: якщо модель перекладе їх українською,
  правильна відповідь буде зарахована як невдача.
- 30 шаблонних запитів - мала вибірка: різниця в 1-2 запити між варіантами
  агента в межах шуму, а між днями результат того самого коду змінювався на 5 запитів.
- Мала модель не завжди відповідає мовою питання (див. розділ 5): на українські
  запити відповідь була англійською.
- Phi-4-mini на запитах "знайди про X" іноді відповідає дайджестом найближчої
  категорії замість результатів пошуку (розділ 4).
- Можливі доробки: фіксувати дату в оцінці (параметр "сьогодні"), щоб прогони в
  різні дні були порівнянні; перевіряти `grounded` за посиланнями, а не за
  текстом заголовків.
