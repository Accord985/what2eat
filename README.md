#TODO: 根据implementation plan， 以用户视角更新README。
# What2Eat

What2Eat is a Python-based AI cooking assistant that turns recipes you discover into meals you can actually make. Share a cooking video, social post, or website through WeChat; What2Eat organizes the recipe, keeps your food inventory up to date, and helps plan your week.

## What it does

### Collect and organize recipes

Send recipe links from Instagram, RedNote (Xiaohongshu), or websites. What2Eat extracts the recipe and keeps its source link alongside details such as:

- Ingredients and quantities
- Difficulty and estimated cooking time, when available
- Required tools and equipment
- Tags such as cuisine or cooking style, tutorial, sauce, and warm & cozy
- Screenshots or GIFs of important steps, especially steps where an ingredient or dish changes state, plus an image of the finished result
- Cooking history, including how many times you have made it

After you cook, What2Eat asks what you made so you can update the recipe’s cooking history. You can also search, review, and edit recipes in the local web app.

### Track food inventory

Keep an inventory of ingredients on hand and update it through the assistant. Inventory helps What2Eat find recipes you can make, plan meals around food you already have, and identify ingredients to buy.

### Make a weekly cooking plan

Choose a planning day in settings; Friday is the default. Each week, What2Eat suggests five to seven flexible lunch or dinner meals using your saved recipes, inventory, and cooking preferences.

What2Eat learns your cooking skills over time. When it needs more context, it asks questions such as how much time you have or what level of difficulty feels comfortable. Discuss the suggestions with the assistant to adjust the plan.

### Prepare a grocery cart

Choose the grocery sites you use. What2Eat can find the ingredients needed for your plan and add them to a shopping cart on those sites. It prepares the cart for your review; it does not place or pay for orders.

## How it fits together

See [菜谱识别架构](architecture.md) for the current OCR, image selection, and DeepSeek Flash workflow.

- **WeChat interface:** Share links, update inventory, discuss meal plans, and tell the assistant what you cooked.
- **Python backend:** Coordinates recipe collection, inventory, cooking history, meal planning, and grocery workflows.
- **Local web app:** Search, browse, and edit your recipe collection and its details.
- **AI provider adapters:** Connect the agent to major AI providers through a replaceable provider layer.
- **Service adapters:** Connect WeChat and supported grocery sites through integration-specific adapters.

The provider and integration layers keep the core cooking features independent of a single AI provider, WeChat product, or grocery site.

## Recipe information

Each recipe brings together its source, ingredients, difficulty, tools, tags, visual step references, and cooking count. The collection can include a mix of video recipes, social posts, and web pages, so the available details may vary by source.

## Project direction

What2Eat brings recipe discovery, food inventory, cooking practice, weekly planning, and grocery preparation into one assistant, with a local site for managing the recipe library.
