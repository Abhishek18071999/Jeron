# Stock research agents

On an India stock page, Preview evidence loads dated facts and stored reports.
GET /stocks/{symbol}/research-agents never invokes a model. The provider and budget
come from Jeron's existing explanation settings. A missing provider leaves the
evidence readable. Local document and CSV reviews remain separate.

Run sends only one role's allowed topics, stock identity and instructions. Financial
quality includes the stock-page accounting warnings. Market conditions covers the
scan, trend, relative performance and volatility. Events separates disclosures and
model-labelled news. Ownership uses NSE filings broadcast by the end of the last
price date, India time. A missing filing is not zero ownership.

Run remaining agents requests unfinished roles sequentially. Stop after this call
prevents further requests. A provider failure stops the batch. Retry is manual.
The cross-check receives accepted analyses and their public evidence. It must cite
original facts from two or more specialist scopes. All roles share a model, so the
review is a second pass rather than independent corroboration.

Each POST requests at most one generation. Interactive Gemini requests stop after one transport attempt.
Other providers can retry transient errors. A transaction lock prevents concurrent panel calls. The existing daily
explanation limit and shared estimated monthly spend apply before each generation.
Zero or missing model rates do not guarantee free usage. Provider billing is authoritative.

Results reuse the explanations table. The role version, question, model, symbol,
price date and serialized evidence must match. The review also depends on exact
accepted specialist row IDs. A refused response never contributes to another role.
The existing numeric, advice and citation checks cannot guarantee factual accuracy.
No agent reads portfolio files or places trades. No changes to strategy gates.

Tests use synthetic inputs and fake providers. Run pytest tests/test_research_agents.py
tests/test_research_agents_db.py against a disposable test database. The DB fixture
clears its tables. Never set JERON_TEST_DATABASE_URL to a working account database.
