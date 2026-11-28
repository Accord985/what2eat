# What2Eat Implementation Plan

## Goal

Build a personal Python cooking assistant that accepts recipe links in WeChat, maintains a searchable and editable recipe library in a local web app, tracks food inventory and cooking history, plans five to seven flexible lunches or dinners each week, and prepares grocery carts without placing orders.

## Architecture and defaults

- Start as a modular monolith: one Python application with clear modules for the web app, domain logic, background jobs, and external adapters.
- Use FastAPI for HTTP endpoints and the local web backend, SQLAlchemy 2 for persistence, and SQLite for the first single-user installation. 
- Use a simple server-rendered local UI for recipe search and editing. Store uploaded media and generated step captures in a managed local media directory, with database records pointing to the files.
- Keep AI, WeChat, recipe-source, and grocery integrations behind internal interfaces. Implement one AI provider first and a second provider before treating the provider interface as stable.
- Run video processing, recipe extraction, and weekly planning as queued background work. The WeChat webhook should acknowledge quickly and hand longer work off to a job worker.
- Record each cooking confirmation as a cooking event; derive the recipe's times-made count from those events.
- Begin with one user and a configurable planning weekday, defaulting to Friday. Persist explicit cooking preferences and skills instead of relying on chat history alone.

## Phases

### Phase 1 — Integration feasibility spike (current phase)

1. Confirm a WeChat Official Account or test account can receive a user-shared recipe URL and send a reply through a webhook.
2. Check whether shared content arrives as a link payload, text containing a URL, or either; support both link and text-message forms in the adapter.
3. Exercise representative public website, Instagram, and RedNote recipe links. Record which content is accessible without the user's login, and whether captions, media files, or useful metadata can be retrieved.
4. Verify the fallback flow: preserve the submitted link and ask for pasted text, a video upload, or screenshots when source content is inaccessible.
5. Write down account requirements, webhook hosting needs, and a go/no-go decision for each source adapter before committing to site-specific extraction.

**Feasibility findings so far:** WeChat Official Account integrations use a configured server URL to receive messages and events; Tencent Cloud's current integration documentation describes ordinary account messages and event pushes through that endpoint ([CloudBase message trigger](https://docs.cloudbase.net/workflow/nodes/triggers/wx)). An older mirror of the account message protocol documents link messages containing title, description, and URL, as well as a short synchronous response window; verify payloads and timing against the actual test account before relying on them ([message format reference](https://www.dba.cn/book/weixinmp/XiaoXiGuanLi/JieShouPuTongXiaoXi.html)).

Meta's current oEmbed API supports embedding public content, but it does not by itself establish access to the underlying recipe video or full caption; retain the source link and test each extraction path ([Meta oEmbed Video reference](https://developers.facebook.com/docs/graph-api/reference/oembed-video)). RedNote's official authorization scope page currently lists `read_notes` as planned, so do not make recipe reading depend on a public RedNote API being available ([RedNote authorization scopes](https://openaccount.xiaohongshu.com/docs/scope)).

| Area | Desk-research result | Live status |
|---|---|---|
| WeChat Official Account | Webhook-based message/event intake is a supported integration pattern; plan to parse both native link messages and text containing URLs. | Not verified against a project account. |
| Instagram | Public embed availability may help retain/display a post, but video/caption extraction needs a separate, tested path. | No sample link tested. |
| RedNote | The official `read_notes` authorization scope is marked planned. Treat direct note reading as unavailable unless a live authorized path proves otherwise. | No sample link tested. |
| Recipe websites | Public pages are the easiest initial source class, but extraction quality depends on each page and must be tested with examples. | No sample link tested. |

**Phase 1 acceptance:** a real test message can be received and acknowledged; the submitted URL is parsed and preserved; duplicate webhook deliveries do not create duplicate imports; a source test matrix records success or a user-assisted fallback for each sample; and no source adapter relies on undocumented access as its only path.

**Remaining Phase 1 inputs:** live WeChat delivery cannot be verified until a suitable WeChat test/official account is configured. Source coverage cannot be measured against the user's actual sharing patterns until representative recipe links are available. Until then, keep the integration code and source support provisional.

### Phase 2 — Recipe library and inventory

- Add recipe, ingredient, equipment, tag, source, visual media, inventory item, and cooking event records.
- Build local pages to add, search, filter, inspect, and edit recipes; allow direct manual entry and correction of AI-extracted fields.
- Support inventory edits through both the web UI and assistant conversation.
- Keep recipe cooking count derived from confirmed cooking events, with event deduplication and editable history.

### Phase 3 — Recipe extraction and visual capture

- Create an asynchronous ingestion pipeline: register source → retrieve permitted/public content → extract text/transcript/media where available → request structured recipe fields from a model → validate and save as a reviewable draft.
- Ask targeted questions for missing quantities, tools, difficulty, or ambiguous instructions rather than guessing silently.
- For accessible video or user uploads, sample frames, identify likely step changes and the finished dish with a vision-capable provider, and generate short GIFs from selected frames.
- Keep the original link and label uncertain or user-supplied details. Add source adapters only after Phase 1 demonstrates a reliable access method.

### Phase 4 — Personalized weekly planning

- Store structured profile preferences: cooking skill, comfortable difficulty, available time, meal preferences, equipment, dietary constraints, and planning weekday/time zone.
- Build candidate plans using ordinary Python constraints for meal count, schedule, inventory, and cooking time; use AI for ranking, explanations, substitutions, and conversational refinement.
- Persist plan versions and meal-level choices so chat edits update a saved plan.
- At the configured weekly time, enqueue a plan generation job. If the local app was offline, offer a catch-up plan on next startup.
- After planned meals, ask what the user cooked and record confirmed cooking events.

### Phase 5 — WeChat experience

- Turn the Phase 1 webhook spike into a production adapter with request authentication, replay/deduplication handling, message parsing, and clear acknowledgements.
- Support pasted URLs, forwarded link payloads, text, and image/video uploads where the chosen account channel permits them.
- Route slow work to the job system and send completion/follow-up messages through the channel's supported reply mechanism.
- Keep bot-facing messages concise and link back to the local recipe site for detailed editing.

### Phase 6 — Grocery cart adapters

- Generate a normalized shopping list from the saved meal plan and inventory before adding products to a site.
- Match products conservatively; ask the user when size, brand, or ingredient equivalence is unclear.
- Add products only through an approved site API or a user-authorized browser integration. Stop at the cart and never submit checkout or payment.
- Implement and maintain one grocery-site adapter at a time.

## Data flow and key records

`Recipe` holds source and editable recipe details. Ingredient lines, tags, required tools, and visual captures are related records. `CookingEvent` records a confirmed cooking occasion and notes; the displayed count is the number of events. `InventoryItem` tracks what is on hand. `MealPlan` and its meal entries preserve weekly suggestions and revisions. `IngestionJob` and `PlanJob` track background work and retries.

## Quality and safety checks

- Test URL parsing, webhook signature validation, message deduplication, extraction into typed recipe fields, cooking-event counts, inventory-aware planning, plan revisions, and grocery checkout prohibition.
- Treat all source pages and model outputs as untrusted input. Validate URLs before fetching, block private-network destinations, enforce download/time/size limits, and store provider credentials outside source control.
- Keep extracted content attributable to its source. Do not make private or login-gated content a prerequisite; ask the user to supply content they can access.
- Keep grocery automation behind an explicit user action and stop at cart review.

## Immediate next actions

1. Configure a WeChat test/official account and expose a temporary HTTPS webhook endpoint for the integration handshake.
2. Use that account to send one plain URL, one native WeChat link share, one Instagram link, and one RedNote link; capture the actual message payload types and acknowledgement behavior.
3. Provide a small representative link set (public websites, Instagram, RedNote) and record accessible text/media and fallbacks in a Phase 1 results table.
4. After those checks, create the Python application scaffold and implement the webhook adapter against the observed payloads.
5. 写一份中文的readme和原来的readme辅助使用
