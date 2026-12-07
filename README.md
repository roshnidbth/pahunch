- **Workflow:** In Indian MSME manufacturers, a dispatch or sales coordinator tracks every customer order from purchase order to delivery by hand: reading PO PDFs, challan photos, transporter sheets and Hindi/English WhatsApp messages from drivers and buyers, then updating Excel and calling people.
- **Input:** Photos of delivery challans, PDF purchase orders, transporter status sheets (CSV/Excel) and WhatsApp text (or voice notes) in Hindi, Hinglish and English.
- **Action:** Pahunch matches each item to the right customer, PO, line item and truck, updates a PO-to-delivery tracker, applies short-shipment, credit, late-delivery (LD) and e-way bill rules, and replies in the sender's language. Invoices, credit overrides and LD credit notes wait for a human to approve; unclear messages get a question, unknown ones get "no match".
- **Proof:** Six scripted demo cases run as automated tests with expected outcomes; every reply is checked so it carries only numbers that come from the records; messy-reference matching is measured against fuzzy string matching on references written differently from the catalogue (`eval/`).

> Superlinked has permission to republish this project as an example.

# 🚚 Pahunch: a PO-to-delivery agent for Indian MSMEs

**Track 1 · Agentic Businesses in India · Infer-a-Thon (Superlinked × GeekRoom)**

**🟢 [Live app (Hugging Face Space)](https://huggingface.co/spaces/futurecar/pahunch)** · **▶️ [Demo video (3 min, real run)](https://drive.google.com/file/d/1S9WZ8VroZ2ES6RmvEmhcQjz3JNI_1Lqr/view?usp=sharing)** · **📑 [Pitch deck (PDF)](https://drive.google.com/file/d/1EinK_kxD-XE5_-GXdqCRigXsgIpInhy8/view?usp=sharing)** · **🧪 [Run it in Google Colab](https://colab.research.google.com/github/roshnidbth/pahunch/blob/main/notebooks/Pahunch_Colab.ipynb)**

*Pahunch* (पहुँच) means "arrival". Drivers say *"gaadi pahunch gayi"*. Buyers ask *"maal kab pahunchega?"*. This agent connects those messages to the purchase order, the challan, the truck and the money.

## The problem

A small steel manufacturer ships 30–50 orders a week. The information arrives scattered:

| What arrives | How | Example |
|---|---|---|
| Customer's purchase order | PDF on email or WhatsApp | `PO-4502: TMT Saria 12 mm Fe-500D, 10 MT` |
| Dispatch challan | Phone photo, with handwritten notes | `12mm - 3 MT baad mein (short)` |
| Truck status | Transporter's daily Excel/CSV | `TS08UB4521 · Delayed - vehicle breakdown · Adilabad` |
| Driver update | Hindi WhatsApp | `शर्मा जी वाला 10 mm सरिया रायपुर पहुँच गया, गाड़ी 7788` |
| Customer question | Hinglish WhatsApp | `mera order kab tak aayega?` |

Nobody retypes these into one place, so short shipments get invoiced in full, customers over their credit limit get fresh dispatches, late deliveries trigger penalty clauses nobody noticed, and e-way bills expire on the road.

## What Pahunch does

```mermaid
flowchart LR
    A[Photo / PDF / CSV / WhatsApp text] --> B[Read: Gemini vision for photos, PDF text layer, sheet parser]
    B --> C[SIE GLiClass: what is this message?]
    B --> D[Typed record: strict patterns for IDs + SIE GLiNER for names, products, places]
    D --> E[SIE bge-m3 + bge-reranker-v2-m3: match customer and items with confidence]
    E --> F{Rules + history}
    F -->|ok| G[Update tracker]
    F -->|money| H[Approval queue: human clicks]
    F -->|unclear| I[Ask a question]
    F -->|unknown| J[Say 'no match']
    G & H & I & J --> K[Reply in sender's language]
    K --> L[SIE guard + number check]
    L --> M[Message + structured JSON]
```

## Superlinked SIE models used, and where

| SIE call | Model | Where | Job |
|---|---|---|---|
| `extract` (classify) | `knowledgator/gliclass-multilang-mini` | `pahunch/agent.py` → `process()` | What kind of message is this (challan, PO, driver update, "kab aayega?", complaint…), in Hindi, Hinglish or English |
| `extract` (entities) | `urchade/gliner_multi-v2.1` | `pahunch/extract.py` → `extract()` | Pulls customer names, people, steel products, cities and vehicle references out of free text in any of the three languages |
| `encode` | `BAAI/bge-m3` | `pahunch/match.py` → `Catalog` | Multilingual embeddings of the customer list, item master and each messy reference |
| `score` (rerank) | `BAAI/bge-reranker-v2-m3` | `pahunch/match.py` → `_sie_match()` | Reranks candidates and gives the 0–1 confidence behind *matched*, *ambiguous (ask)* and *no match* |
| `extract` (classify) as guard | `knowledgator/gliclass-multilang-mini` | `pahunch/reply.py` → `guard_message()` | Checks every outgoing message: polite status update, or does it promise a discount/waiver/payment, or sound rude? Flagged messages wait for a human |

Gemini (frontier LLM) reads challan photos and rewrites replies to sound natural. A rewrite that changes any number is thrown away and the fact-filled template is used instead.

## Rules the agent applies

| Rule | Uses | Outcome |
|---|---|---|
| R1 Short shipment | challan lines vs PO lines | Invoice only what was dispatched (needs approval), create a backorder, tell the customer |
| R2 On time? | ETA vs promised date | Status update or late flag |
| R3 E-way bill validity | valid-until vs ETA | Task to extend before the truck moves |
| R4 Credit limit | outstanding invoices + new order vs limit | New PO held; override needs approval |
| R5 Overdue history | invoices overdue > 45 days | New PO held |
| R6 Price check | PO total vs list price | Flag mismatch |
| R7 Never guess between orders | open POs of the customer | Ask which one |
| R8 No match | PO / customer not in records | Say so, ask for the PO copy |
| R9 Liquidated damages | PO's LD clause × days late | LD amount for approval |

**Needs a human:** releasing an invoice, overriding a credit hold, accepting LD / issuing a credit note, and any message the guard flags. Every action is logged in `runs/actions.jsonl` and shown in the app.

## Demo cases (synthetic data, `samples/`)

| # | Input | Language | Shows |
|---|---|---|---|
| 1 | Photo of challan DN-1123 | English + Hinglish note | Short shipment found (12 of 15 MT), invoice held for approval, Hindi message to the buyer |
| 2 | Driver's WhatsApp | Hindi (Devanagari) | **Messy reference**: "शर्मा जी वाला 10 mm सरिया … गाड़ी 7788" → PO-4471 / DN-1123; on time, e-way bill OK |
| 3 | PDF purchase order PO-4502 | English | **Held by a rule**: over credit limit and an invoice 60 days overdue; override needs approval; Hinglish reply |
| 4 | Transporter CSV (4 rows) | English | Late truck → LD amount for approval + e-way bill extension task; one row matches nothing and is flagged |
| 5 | "mera order kab tak aayega?" | Hinglish | **Asks a question**: two open orders, so it asks which one instead of guessing |
| 6 | "status of PO 7781" from Kumar Steels | English | **No match**: says so instead of guessing |

Each run produces the reply and a structured JSON record (`runs/<case>.json`).

## Closest existing product

**FourKites / project44** (real-time shipment visibility platforms) track loads using GPS, telematics and carrier system integrations for large shippers. Indian MSMEs mostly don't have those integrations: their "tracking data" is a driver's Hindi WhatsApp, a photographed challan and a transporter's Excel sheet. Pahunch reads those directly, ties them to the PO and the customer's credit and penalty terms, and talks back in the customer's language, with a human approving anything that touches money.

## Results

`python -m eval.run_eval` writes [`eval/results.md`](eval/results.md): how many of 24 messy references (Hinglish, Hindi, abbreviations, sizes written as words) are matched correctly, by fuzzy string matching vs SIE.

<!-- Paste the table from eval/results.md here after running the notebook. -->

## Run it

**Live:** [huggingface.co/spaces/futurecar/pahunch](https://huggingface.co/spaces/futurecar/pahunch) runs the open-source SIE server and the app on a free Space. If it has been asleep, the first load takes a few minutes while SIE and the models install.

### Google Colab (easiest, from any laptop)
Open `notebooks/Pahunch_Colab.ipynb` in Colab → T4 GPU → add `GEMINI_API_KEY` in Secrets → *Run all*. It starts the open-source SIE server, runs the six cases, measures matching and prints a public link to the app.

### Linux / macOS
```bash
pip install "sie-server[local]" && sie-server serve --port 8080 &   # Python 3.12; or SIE Serverless with SIE_API_KEY
export SIE_BASE_URL=http://localhost:8080 GEMINI_API_KEY=...
pip install -r requirements.txt
python -m scripts.run_demo      # six cases in the terminal
python -m eval.run_eval         # matching accuracy -> eval/results.md
python app.py                   # http://localhost:7860
```

### Tests (no GPU or keys)
```bash
python -m pytest -q tests       # all six cases with offline stand-ins for SIE and Gemini
```

## Layout

```
pahunch/
  perceive.py  read photo / PDF / CSV / text / voice
  extract.py   typed record: strict ID patterns + SIE GLiNER
  match.py     customer + item matching with SIE (encode + rerank), confidence, ask / no-match
  agent.py     rules, tracker updates, approvals, JSON output
  reply.py     Hindi / Hinglish / English replies, Gemini rewrite with number check, SIE guard
  sie.py       SIE client wrapper (every call timed and shown in the app)
  data/        synthetic customers, items, POs, dispatches, invoices
app.py         Gradio app: Inbox · Tracker & approvals · Guard test · Action log
samples/       demo inputs (challan photo, PO PDF, transporter CSV, messages)
eval/          matching evaluation
notebooks/     Colab notebook
```

All company names, people, numbers and documents in this repository are **synthetic** and made up for the demo.

## License

MIT
