import os
import json
from dotenv import load_dotenv
from telegram import Update, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from google import genai 
from google.genai import types

load_dotenv()

# ✅ Configure with NEW SDK
client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))

# Test API connection
try:
    test_response = client.models.generate_content(
        model='gemini-2.5-flash',  
        contents='Say "API working!" in one word'
    )
    print(f"✅ Gemini API connected: {test_response.text}")
except Exception as e:
    print(f"❌ Gemini API Error: {e}")
    print("\n🔧 Troubleshooting:")
    print("1. Uninstall old library: pip uninstall google-generativeai")
    print("2. Install new SDK: uv add google-genai")
    print("3. Check your GEMINI_API_KEY in .env file")
    print("4. Get new key at: https://aistudio.google.com/app/apikey")
    exit(1)

# Storage for shopping lists
STORAGE_FILE = 'shopping_lists.json'

def load_shopping_lists():
    """Load shopping lists from file"""
    if os.path.exists(STORAGE_FILE):
        with open(STORAGE_FILE, 'r') as f:
            return json.load(f)
    return {}

def save_shopping_lists(lists):
    """Save shopping lists to file"""
    with open(STORAGE_FILE, 'w') as f:
        json.dump(lists, f, indent=2)

shopping_lists = load_shopping_lists()

# ✅ Updated helper function with NEW SDK
async def call_gemini(prompt, max_retries=3):
    """Call Gemini with retry logic"""
    import time
    
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model='gemini-2.5-flash',  # ✅ Stable model
                contents=prompt
            )
            return response.text
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "quota" in error_str.lower():
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt
                    print(f"⚠️ Rate limit hit, waiting {wait_time}s...")
                    time.sleep(wait_time)
                else:
                    return "⚠️ I'm experiencing high demand. Try again in a moment!"
            else:
                print(f"❌ Gemini API Error: {e}")
                return "❌ Sorry, I encountered an error. Please try again!"
    
    return "❌ Service temporarily unavailable. Please try again!"

# Command Handlers

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Send welcome message"""
    user = update.effective_user
    welcome_message = f"""👋 Hi {user.first_name}! I'm your Smart Grocery Assistant!

I can help you:
🛒 Manage your shopping list
💡 Suggest recipes
💰 Estimate costs
📝 Keep track of what you need

**Commands:**
/add - Add items to your list
/remove - Remove items
/list - Show your current list
/recipes - Get recipe ideas
/budget - Estimate total cost
/clear - Clear your entire list

Or just chat naturally! Try:
"Add milk and eggs"
"What can I cook?"
"How much will this cost?"
"""
    
    keyboard = [
        [KeyboardButton("📝 Show List"), KeyboardButton("➕ Add Items")],
        [KeyboardButton("🍳 Recipe Ideas"), KeyboardButton("💰 Check Budget")],
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    
    await update.message.reply_text(welcome_message, reply_markup=reply_markup)

async def show_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show current shopping list"""
    user_id = str(update.effective_user.id)
    user_list = shopping_lists.get(user_id, [])
    
    if not user_list:
        await update.message.reply_text("🛒 Your shopping list is empty!\n\nTry: /add milk, eggs, bread")
        return
    
    message = "🛒 **Your Shopping List:**\n\n"
    for i, item in enumerate(user_list, 1):
        message += f"{i}. ✓ {item}\n"
    
    message += f"\n**Total items:** {len(user_list)}"
    
    await update.message.reply_text(message, parse_mode='Markdown')

async def add_items(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Add items to shopping list"""
    user_id = str(update.effective_user.id)
    
    if context.args:
        text = ' '.join(context.args)
    else:
        await update.message.reply_text("📝 What items do you want to add?\n\nExample: /add milk, eggs, bread")
        return
    
    # Extract items using Gemini
    items = await extract_items_with_gemini(text)
    
    if not items:
        await update.message.reply_text("❌ I couldn't find any items. Try again!")
        return
    
    # Add to list
    if user_id not in shopping_lists:
        shopping_lists[user_id] = []
    
    new_items = []
    for item in items:
        if item.lower() not in [i.lower() for i in shopping_lists[user_id]]:
            shopping_lists[user_id].append(item)
            new_items.append(item)
    
    save_shopping_lists(shopping_lists)
    
    if new_items:
        response = f"✅ Added to your list:\n"
        for item in new_items:
            response += f"• {item}\n"
        response += f"\n📊 Total items: {len(shopping_lists[user_id])}"
    else:
        response = "ℹ️ All these items are already in your list!"
    
    await update.message.reply_text(response)

async def remove_items(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Remove items from shopping list"""
    user_id = str(update.effective_user.id)
    
    if user_id not in shopping_lists or not shopping_lists[user_id]:
        await update.message.reply_text("🛒 Your list is empty! Nothing to remove.")
        return
    
    if context.args:
        text = ' '.join(context.args)
    else:
        await update.message.reply_text("🗑️ What items do you want to remove?\n\nExample: /remove milk")
        return
    
    items = await extract_items_with_gemini(text)
    
    removed_items = []
    for item in items:
        for list_item in shopping_lists[user_id]:
            if item.lower() in list_item.lower():
                shopping_lists[user_id].remove(list_item)
                removed_items.append(list_item)
                break
    
    save_shopping_lists(shopping_lists)
    
    if removed_items:
        response = f"🗑️ Removed: {', '.join(removed_items)}\n\n📊 Remaining: {len(shopping_lists[user_id])}"
    else:
        response = "❌ Couldn't find those items in your list."
    
    await update.message.reply_text(response)

async def clear_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Clear entire shopping list"""
    user_id = str(update.effective_user.id)
    
    if user_id in shopping_lists:
        count = len(shopping_lists[user_id])
        shopping_lists[user_id] = []
        save_shopping_lists(shopping_lists)
        await update.message.reply_text(f"🗑️ Cleared {count} items from your list!")
    else:
        await update.message.reply_text("🛒 Your list was already empty!")

async def get_recipes(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Suggest recipes"""
    user_id = str(update.effective_user.id)
    user_list = shopping_lists.get(user_id, [])
    
    if not user_list:
        await update.message.reply_text("🛒 Your list is empty! Add some items first.")
        return
    
    await update.message.reply_text("🍳 Let me think of some recipes...")
    
    prompt = f"""Given these grocery items: {', '.join(user_list)}

Suggest 3 simple, practical recipes. For each recipe include:
- 🍽️ Recipe name (with emoji)
- ⏱️ Cook time
- 📝 Missing ingredients (if any)
- 💡 One-line description

Keep it concise and practical. Format nicely with emojis."""

    response_text = await call_gemini(prompt)
    await update.message.reply_text(response_text)

async def get_budget(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Estimate budget"""
    user_id = str(update.effective_user.id)
    user_list = shopping_lists.get(user_id, [])
    
    if not user_list:
        await update.message.reply_text("🛒 Your list is empty! Add some items first.")
        return
    
    await update.message.reply_text("💰 Calculating price estimates...")
    
    prompt = f"""Estimate the total cost for these grocery items in USD (typical US supermarket prices):

{chr(10).join([f"• {item}" for item in user_list])}

Provide:
1. Price range per item (min-max)
2. Estimated total (min-max)
3. One money-saving tip

Be realistic and helpful. Format nicely with emojis."""

    response_text = await call_gemini(prompt)
    await update.message.reply_text(response_text)

async def extract_items_with_gemini(text):
    """Extract items from natural language"""
    prompt = f"""Extract grocery/shopping items from this text: "{text}"

Return ONLY a comma-separated list of items, nothing else.
Clean up the items (lowercase, singular form).

Example input: "I need milk, 2 eggs, and some bread"
Example output: milk, eggs, bread

Your output:"""
    
    response_text = await call_gemini(prompt)
    items = [item.strip() for item in response_text.split(',') if item.strip()]
    return items

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle natural language messages"""
    user_id = str(update.effective_user.id)
    text = update.message.text.lower()
    
    # Quick action buttons
    if text == "📝 show list":
        await show_list(update, context)
        return
    elif text == "🍳 recipe ideas":
        await get_recipes(update, context)
        return
    elif text == "💰 check budget":
        await get_budget(update, context)
        return
    elif text == "➕ add items":
        await update.message.reply_text("📝 What items do you want to add?\n\nJust type them naturally!")
        return
    
    # Natural language processing
    user_list = shopping_lists.get(user_id, [])
    
    prompt = f"""You are a helpful grocery shopping assistant.

Current shopping list: {', '.join(user_list) if user_list else 'empty'}
User message: "{update.message.text}"

Determine the user's intent:
1. If they want to ADD items -> respond with "ACTION:ADD" followed by the items
2. If they want to REMOVE items -> respond with "ACTION:REMOVE" followed by the items
3. If they want to see LIST -> respond with "ACTION:LIST"
4. If they want RECIPES -> respond with "ACTION:RECIPES"
5. If they want BUDGET/COST -> respond with "ACTION:BUDGET"
6. Otherwise, give a helpful conversational response

Keep responses friendly and concise (under 100 words)."""

    ai_response = await call_gemini(prompt)
    
    # Parse action
    if "ACTION:ADD" in ai_response:
        items_text = ai_response.split("ACTION:ADD")[1].strip()
        items = await extract_items_with_gemini(items_text)
        
        if user_id not in shopping_lists:
            shopping_lists[user_id] = []
        
        for item in items:
            if item.lower() not in [i.lower() for i in shopping_lists[user_id]]:
                shopping_lists[user_id].append(item)
        
        save_shopping_lists(shopping_lists)
        await update.message.reply_text(f"✅ Added: {', '.join(items)}\n\n📊 Total: {len(shopping_lists[user_id])} items")
    
    elif "ACTION:LIST" in ai_response:
        await show_list(update, context)
    
    elif "ACTION:RECIPES" in ai_response:
        await get_recipes(update, context)
    
    elif "ACTION:BUDGET" in ai_response:
        await get_budget(update, context)
    
    else:
        clean_response = ai_response.replace("ACTION:", "").strip()
        await update.message.reply_text(clean_response)

def main():
    """Start the bot"""
    application = Application.builder().token(os.getenv('TELEGRAM_BOT_TOKEN')).build()
    
    # Register handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("list", show_list))
    application.add_handler(CommandHandler("add", add_items))
    application.add_handler(CommandHandler("remove", remove_items))
    application.add_handler(CommandHandler("clear", clear_list))
    application.add_handler(CommandHandler("recipes", get_recipes))
    application.add_handler(CommandHandler("budget", get_budget))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    print("🤖 Bot is running with NEW Google GenAI SDK...")
    print("✅ Model: gemini-2.5-flash")
    print("✅ SDK: google-genai (NEW)")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()