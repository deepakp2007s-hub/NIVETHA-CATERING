import asyncio
from datetime import datetime, timezone
from app.db.mongo import customer_db

foods_collection = customer_db["foods"]

# FoodCategory values allowed in foods.py:
# "Breakfast", "Lunch", "Dinner", "Sweets"
FOOD_ITEMS = [
    # ==================== BREAKFAST (16) ====================
    {
        "name": "Ven Pongal (வெண் பொங்கல்)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Traditional South Indian rice and dal pongal with ghee."
    },
    {
        "name": "Milagu Pongal (மிளகு பொங்கல்)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Pongal seasoned with black pepper and cumin."
    },
    {
        "name": "Idli (இட்லி)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Soft steamed rice and lentil cakes."
    },
    {
        "name": "Mini Idli (மினி இட்லி)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Small soft steamed idlis."
    },
    {
        "name": "Rava Idli (ரவை இட்லி)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Soft steamed semolina idlis."
    },
    {
        "name": "Dosa (தோசை)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Crispy South Indian rice and lentil dosa."
    },
    {
        "name": "Masala Dosa (மசாலா தோசை)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Crispy dosa filled with potato masala."
    },
    {
        "name": "Ghee Roast (நெய் ரோஸ்ட்)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Crispy dosa roasted with ghee."
    },
    {
        "name": "Uthappam (ஊத்தப்பம்)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Soft and thick South Indian pancake."
    },
    {
        "name": "Poori (பூரி)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Deep-fried fluffy wheat bread."
    },
    {
        "name": "Rava Upma (ரவை உப்புமா)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Traditional semolina upma."
    },
    {
        "name": "Semiya Upma (சேமியா உப்புமா)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Vermicelli upma with vegetables."
    },
    {
        "name": "Vegetable Kichadi (காய்கறி கிச்சடி)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Soft semolina kichadi with vegetables."
    },
    {
        "name": "Medu Vadai (மெது வடை)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Crispy outside and soft inside urad dal vadai."
    },
    {
        "name": "Masala Vadai (மசால் வடை)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Crispy chana dal masala vadai."
    },
    {
        "name": "Potato Bonda (உருளைக்கிழங்கு போண்டா)",
        "category": "Breakfast",
        "is_vegetarian": True,
        "description": "Spiced potato filling coated in gram flour."
    },

    # ==================== LUNCH (25) ====================
    {
        "name": "White Rice (வெள்ளைச் சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Steamed white rice."
    },
    {
        "name": "Sambar Rice (சாம்பார் சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Rice cooked with lentils and vegetables."
    },
    {
        "name": "Curd Rice (தயிர் சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Traditional tempered rice mixed with curd."
    },
    {
        "name": "Lemon Rice (எலுமிச்சை சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Tangy lemon-flavoured rice."
    },
    {
        "name": "Tomato Rice (தக்காளி சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "South Indian spiced tomato rice."
    },
    {
        "name": "Tamarind Rice (புளியோதரை)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Traditional tamarind-flavoured rice."
    },
    {
        "name": "Coconut Rice (தேங்காய் சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Rice mixed with fresh coconut and seasoning."
    },
    {
        "name": "Mint Rice (புதினா சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Aromatic mint-flavoured rice."
    },
    {
        "name": "Ghee Rice (நெய் சாதம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Fragrant rice cooked with ghee and spices."
    },
    {
        "name": "Veg Biryani (காய்கறி பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Aromatic vegetable biryani."
    },
    {
        "name": "Chicken Biryani (சிக்கன் பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Traditional aromatic chicken biryani."
    },
    {
        "name": "Mutton Biryani (மட்டன் பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Slow-cooked mutton biryani."
    },
    {
        "name": "Egg Biryani (முட்டை பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Spiced biryani cooked with eggs."
    },
    {
        "name": "Fish Biryani (மீன் பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Traditional fish biryani."
    },
    {
        "name": "Prawn Biryani (இறால் பிரியாணி)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Coastal-style prawn biryani."
    },
    {
        "name": "Chicken Curry (சிக்கன் குழம்பு)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Traditional spicy chicken curry."
    },
    {
        "name": "Mutton Curry (மட்டன் குழம்பு)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Traditional mutton curry."
    },
    {
        "name": "Fish Curry (மீன் குழம்பு)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "South Indian fish curry."
    },
    {
        "name": "Egg Masala (முட்டை மசாலா)",
        "category": "Lunch",
        "is_vegetarian": False,
        "description": "Boiled eggs cooked in spicy masala."
    },
    {
        "name": "Paneer Butter Masala (பன்னீர் பட்டர் மசாலா)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Paneer cubes in rich buttery tomato gravy."
    },
    {
        "name": "Vegetable Kurma (காய்கறி குருமா)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Mixed vegetables cooked in kurma gravy."
    },
    {
        "name": "Sambar (சாம்பார்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Traditional lentil and vegetable sambar."
    },
    {
        "name": "Rasam (ரசம்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Traditional South Indian spiced rasam."
    },
    {
        "name": "Vegetable Poriyal (காய்கறி பொரியல்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "South Indian vegetable stir-fry."
    },
    {
        "name": "Potato Fry (உருளைக்கிழங்கு வறுவல்)",
        "category": "Lunch",
        "is_vegetarian": True,
        "description": "Spicy potato fry."
    },

    # ==================== DINNER (8) ====================
    {
        "name": "Parotta (பரோட்டா)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Flaky layered South Indian parotta."
    },
    {
        "name": "Chapathi (சப்பாத்தி)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Soft whole-wheat flatbread."
    },
    {
        "name": "Phulka (புல்கா)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Soft puffed whole-wheat bread."
    },
    {
        "name": "Veg Kothu Parotta (சைவ கொத்து பரோட்டா)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Chopped parotta tossed with vegetables and spices."
    },
    {
        "name": "Egg Kothu Parotta (முட்டை கொத்து பரோட்டா)",
        "category": "Dinner",
        "is_vegetarian": False,
        "description": "Chopped parotta tossed with eggs and spices."
    },
    {
        "name": "Chicken Kothu Parotta (சிக்கன் கொத்து பரோட்டா)",
        "category": "Dinner",
        "is_vegetarian": False,
        "description": "Chopped parotta tossed with chicken and spices."
    },
    {
        "name": "Idiyappam (இடியாப்பம்)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Soft steamed rice string hoppers."
    },
    {
        "name": "Appam (ஆப்பம்)",
        "category": "Dinner",
        "is_vegetarian": True,
        "description": "Soft-centred fermented rice and coconut pancake."
    },

    # ==================== SWEETS (15) ====================
    {
        "name": "Sakkarai Pongal (சர்க்கரைப் பொங்கல்)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional sweet pongal with jaggery and ghee."
    },
    {
        "name": "Paal Payasam (பால் பாயாசம்)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional creamy milk payasam."
    },
    {
        "name": "Semiya Payasam (சேமியா பாயாசம்)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Vermicelli payasam with cashews and raisins."
    },
    {
        "name": "Laddu (லட்டு)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional sweet boondi laddu."
    },
    {
        "name": "Jalebi (ஜிலேபி)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Crispy sweet soaked in sugar syrup."
    },
    {
        "name": "Badusha (பாதுஷா)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Flaky traditional Indian sweet."
    },
    {
        "name": "Gulab Jamun (குலாப் ஜாமுன்)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Soft milk-based sweet soaked in sugar syrup."
    },
    {
        "name": "Mysore Pak (மைசூர் பாகு)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional ghee-rich Mysore sweet."
    },
    {
        "name": "Rava Kesari (ரவை கேசரி)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Ghee-roasted semolina sweet."
    },
    {
        "name": "Carrot Halwa (கேரட் அல்வா)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Rich carrot halwa cooked with milk and ghee."
    },
    {
        "name": "Wheat Halwa (கோதுமை அல்வா)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional Tirunelveli-style wheat halwa."
    },
    {
        "name": "Poli (போளி)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Sweet paruppu or coconut stuffed poli."
    },
    {
        "name": "Coconut Burfi (தேங்காய் பர்பி)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional coconut-based sweet."
    },
    {
        "name": "Jangiri (ஜாங்கிரி)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Traditional sweet soaked in sugar syrup."
    },
    {
        "name": "Rasgulla (ரசகுல்லா)",
        "category": "Sweets",
        "is_vegetarian": True,
        "description": "Soft spongy milk-based sweet balls."
    }
]

async def seed():
    now = datetime.now(timezone.utc)
    await foods_collection.delete_many({})

    docs = []
    for item in FOOD_ITEMS:
        docs.append({
            "name": item["name"],
            "category": item["category"],
            "description": item["description"],
            "is_available": True,
            "image_url": None,
            "is_vegetarian": item["is_vegetarian"],
            "created_at": now,
            "updated_at": now,
        })

    result = await foods_collection.insert_many(docs)
    print(f"Successfully inserted {len(result.inserted_ids)} foods into customer_db['foods']!")

if __name__ == "__main__":
    asyncio.run(seed())