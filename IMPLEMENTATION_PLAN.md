# What2Eat Implementation Plan

## Goal

Build a personal Python cooking assistant that accepts recipe links sent to a dedicated WeChat account, maintains a searchable and editable recipe library in a local web app, tracks food inventory and cooking history, plans five to seven flexible lunches or dinners each week, and prepares grocery carts without placing orders. The dedicated account is used only for the assistant integration; do not connect the user's everyday personal account as the bot account.

## Architecture and defaults

- Start as a modular monolith: one Python application with clear modules for the web app, domain logic, background jobs, and external adapters.
- Use FastAPI for HTTP endpoints and the local web backend, SQLAlchemy 2 for persistence, and SQLite for the first single-user installation. 
- Use a simple server-rendered local UI for recipe search and editing. Store uploaded media and generated step captures in a managed local media directory, with database records pointing to the files.
- Keep AI, WeChat, recipe-source, and grocery integrations behind internal interfaces. Use DeepSeek as the default AI provider for the initial implementation; add other providers later when there is a concrete need, keeping provider-specific calls behind a small internal interface.
- Run video processing, recipe extraction, and weekly planning as queued background work. A local listener wakes the agent when it detects a new WeChat notification; scheduled checks provide a fallback for missed notifications. The agent queues new links for processing, and immediate acknowledgement is not assumed.
- Make the dedicated WeChat account a link-only intake channel: accept only a URL from a plain-text message or native link share, reject other message types with a brief prompt, and avoid retaining sender identity or unrelated message data.
- Apply data minimization across the pipeline. Do not persist sender identifiers unless required for short-term reply/deduplication; do not send WeChat identity or message metadata to DeepSeek. Send only the source URL and the minimum page content needed for recipe extraction, and keep operational logs free of message bodies, credentials, and personal identifiers.
- Record each cooking confirmation as a cooking event; derive the recipe's times-made count from those events.
- Begin with one user and a configurable planning weekday, defaulting to Friday. Persist explicit cooking preferences and skills instead of relying on chat history alone.

## Phases

### Phase 1 — Integration feasibility spike (current phase)

1. Evaluate whether a dedicated WeChat personal account can safely and reliably receive messages and send replies through a supported integration path. Do not assume a public-account webhook exists for personal accounts; document any platform restrictions, automation-library requirements, session handling, and account-risk implications before implementation.
   Evaluate DeepSeek Harness computer use as a candidate: test a local notification listener that wakes the agent and a scheduled fallback that opens the desktop client, reuses a valid session or signs in as supported, and collects new links. Record whether missed messages can be recovered after downtime. Check notification reliability and content, desktop availability, locked-screen behavior, login verification, platform restrictions, and whether the listener and scheduler can run unattended. Do not assume notifications arrive while WeChat is logged out or the computer is asleep.
2. Using the selected dedicated account and integration path, check whether shared content arrives as a native link payload or plain-text URL. Accept only these link-bearing forms; reject plain text without a URL, images, and videos with a short explanation that the account currently accepts links only.
3. Exercise representative public website, Instagram, and RedNote recipe links. Record which content is accessible without the user's login, and whether captions, media files, or useful metadata can be retrieved.
4. Validate one-time bulk import paths for existing saved recipes: accept an exported URL/JSON/CSV list, deduplicate links, and preserve source/platform metadata before queueing normal recipe ingestion.
5. For Xiaohongshu, evaluate the community Chrome extension [xhs-favorites-exporter](https://github.com/PCPrincipal67/xhs-favorites-exporter) as an optional user-operated way to export the default favorites list to JSON. It reads the user's already logged-in browser page and exports note metadata and links (including video-note type), not the video files; it does not support grouped favorites. Test with a small sample and keep the JSON import format decoupled from that extension.
6. For Instagram, ask the user to request an account archive through Meta's [Export your information](https://help.instagram.com/181231772500920) flow, then inspect a real archive to determine whether saved items and their links are included in the chosen export. Treat this as a saved-post/link import path only: do not assume it contains video files from other creators.
7. Verify the fallback flow: preserve each submitted link and ask for pasted text or screenshots when source content is inaccessible. Write down account setup, integration and hosting requirements, account-risk implications, and a go/no-go decision before committing to this channel or site-specific extraction.

**Feasibility findings so far:** The prior Official Account webhook approach is removed. A dedicated personal WeChat account is now the intended user-facing channel, but its message automation and reply path have not been verified. Phase 1 must establish a supported, sufficiently reliable integration method and test it with the dedicated account before implementation proceeds.

Meta's current oEmbed API supports embedding public content, but it does not by itself establish access to the underlying recipe video or full caption; retain the source link and test each extraction path ([Meta oEmbed Video reference](https://developers.facebook.com/docs/graph-api/reference/oembed-video)). RedNote's official authorization scope page currently lists `read_notes` as planned, so do not make recipe reading depend on a public RedNote API being available ([RedNote authorization scopes](https://openaccount.xiaohongshu.com/docs/scope)).

For bootstrapping an existing saved collection, use user-provided exports as a separate input from ongoing WeChat submissions. The community [xhs-favorites-exporter Chrome extension](https://github.com/PCPrincipal67/xhs-favorites-exporter) documents JSON export of the default Xiaohongshu favorites list (note IDs, titles, links, authors, covers, and note type); it does not download video files and does not support grouped favorites. Instagram provides an account information export flow through Meta Accounts Center ([official instructions](https://help.instagram.com/181231772500920)); confirm the actual archive's saved-items contents and format with a user-provided sample. For both platforms, the target is importing links and metadata into the recipe ingestion queue; downloading every saved video is not a prerequisite.

| Area | Desk-research result | Live status |
|---|---|---|
| Dedicated WeChat account | Intended link-only intake channel. Personal-account automation must be verified; do not assume Official Account webhook capabilities apply. | Integration method and account behavior not yet verified. |
| Instagram | Meta offers account-information export; inspect a real archive for saved-item links. Public embed may help retain/display a post, but does not establish access to the underlying video or full caption. | Export format and saved-item coverage not verified with the user's archive. |
| RedNote | The official `read_notes` authorization scope is marked planned. A community Chrome extension, [xhs-favorites-exporter](https://github.com/PCPrincipal67/xhs-favorites-exporter), documents JSON export of the default favorites list, including links and note types, but not video files or grouped favorites. | Extension not yet tested with the user's account; import a small sample first. |
| Recipe websites | Public pages are the easiest initial source class, but extraction quality depends on each page and must be tested with examples. | No sample link tested. |

**Phase 1 acceptance:** a notification triggers a run that receives and preserves a real test link; a scheduled fallback recovers a link missed while the agent was offline; repeated runs do not create duplicate imports; non-link message content and sender identifiers are absent from application storage and logs; a sample bulk-export file can be parsed into deduplicated source links; and a source test matrix records success or a user-assisted fallback for each sample. Record any client-side message storage separately and verify acknowledgement only if the chosen integration supports it.

**Remaining Phase 1 inputs:** live delivery cannot be verified until the dedicated WeChat account and candidate integration method are available for a test. Source coverage cannot be measured against the user's actual sharing patterns until representative recipe links are available. Keep the integration provisional until the account-risk and reliability checks pass.

### Phase 2 — Recipe library and inventory

- Add recipe, ingredient, equipment, tag, source, visual media, inventory item, and cooking event records.
- Build local pages to add, search, filter, inspect, and edit recipes; allow direct manual entry and correction of AI-extracted fields.
- Support one-time bulk import of user-provided CSV/JSON exports or plain URL lists (including Xiaohongshu favorites exports and Instagram saved-item exports when available); show a reviewable import summary, deduplicate by canonical source URL/note ID, and queue accepted links through the normal ingestion pipeline.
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

### Phase 5 — Dedicated WeChat account experience

- Turn the Phase 1 validated integration into a production adapter for the dedicated WeChat account. Implement the authentication/session protections, replay/deduplication handling, message parsing, and clear acknowledgements supported by that integration method.
- While the dedicated WeChat client is logged in, use a local notification listener to wake the agent for new messages, subject to Phase 1 verification. Run checks at a configurable interval as a fallback and catch up after the host becomes available. Deduplicate across notification-triggered and scheduled runs. Reuse an existing login when possible; if login, QR confirmation, verification, or a locked desktop blocks a run, report the blocked state locally and resume after the user resolves it. Do not assume passwords alone can complete login or that notifications arrive while the client is logged out or the computer is asleep.
- The user may provide the dedicated account credentials to the local agent through an operating-system credential store, if supported by the selected client. Restrict access to the local account; never put passwords, verification codes, session tokens, or raw screenshots containing them in prompts, logs, source control, or DeepSeek requests. Verify that the chosen computer-use client can enforce this before enabling credential entry; otherwise require user-assisted login. Screen contents sent to a cloud model can expose private information, so disclose and minimize them.
- Accept only URLs in plain-text messages or native forwarded link payloads. Reject other text, images, and video uploads with a concise link-only instruction.
- Route slow work to the job system and send completion/follow-up messages through the channel's supported reply mechanism.
- Keep bot-facing messages concise and link back to the local recipe site for detailed editing.
- Do not persist sender identifiers, names, avatars, or raw message payloads. Use a sender identifier only transiently when needed to reply or deduplicate; strip it before enqueueing recipe extraction. Do not send sender identity or WeChat-specific metadata to AI providers. Protect the dedicated account's login/session credentials as secrets and keep them out of source control and logs.

### Phase 6 — Grocery cart adapters

- Generate a normalized shopping list from the saved meal plan and inventory before adding products to a site.
- Match products conservatively; ask the user when size, brand, or ingredient equivalence is unclear.
- Add products only through an approved site API or a user-authorized browser integration. Stop at the cart and never submit checkout or payment.
- Implement and maintain one grocery-site adapter at a time.

## Data flow and key records

`Recipe` holds source and editable recipe details. Ingredient lines, tags, required tools, and visual captures are related records. `CookingEvent` records a confirmed cooking occasion and notes; the displayed count is the number of events. `InventoryItem` tracks what is on hand. `MealPlan` and its meal entries preserve weekly suggestions and revisions. `IngestionJob` and `PlanJob` track background work and retries.

## Quality and safety checks

- Test URL parsing, the selected WeChat adapter's authentication/session handling, message deduplication, extraction into typed recipe fields, cooking-event counts, inventory-aware planning, plan revisions, and grocery checkout prohibition.
- Treat all source pages and model outputs as untrusted input. Validate URLs before fetching, block private-network destinations, enforce download/time/size limits, and store provider credentials outside source control.
- Minimize personal data: retain only recipe source URLs and recipe-related content needed by the application; redact sender identifiers and raw message bodies from logs; send DeepSeek only the URL/content and prompt context required for extraction, never WeChat identifiers or unrelated metadata.
- Keep extracted content attributable to its source. Do not make private or login-gated content a prerequisite; ask the user to supply content they can access.
- Keep grocery automation behind an explicit user action and stop at cart review.

## Immediate next actions

1. Try [xhs-favorites-exporter](https://github.com/PCPrincipal67/xhs-favorites-exporter) on a small portion of the default Xiaohongshu favorites list; inspect its JSON fields, missing links/tokens, and behavior before exporting the full collection.
2. Request an Instagram information export with saved activity included if that category is available; inspect whether it provides saved-post URLs and record the observed format. Do not expect other creators' video files in the archive.
3. Define and implement a small bulk-import parser for URL lists and the observed export formats; preview and deduplicate entries before queuing recipe extraction.
4. Choose a dedicated WeChat account and test notification-triggered agent runs plus scheduled catch-up, including link receipt, replies, session persistence, missed notifications, and account-risk implications. Proceed only if the method is sufficiently reliable for personal use.
5. From an ordinary WeChat account, send a plain URL and a native link share to the dedicated account; capture the actual payloads, reply behavior, and any restrictions.
6. Provide a small representative link set (public websites, Instagram, RedNote) and record accessible text/media and fallbacks in a Phase 1 results table.
7. After those checks, create the Python application scaffold and implement the validated WeChat adapter.
8. 写一份中文的readme作为原来readme的参考
