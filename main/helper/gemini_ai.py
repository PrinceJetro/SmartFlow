import google.generativeai as genai
from django.conf import settings

genai.configure(api_key="")

model = genai.GenerativeModel("gemini-2.5-flash")


def generate_business_insight(
    business_name,
    top_product,
    total_sales,
    total_quantity,
    avg_sale,
    stock_level,
):
    prompt = f"""
    You are an AI retail finance assistant for Nigerian SMEs.

    Business: {business_name}
    Best selling product: {top_product}
    Total revenue: ₦{total_sales}
    Total units sold: {total_quantity}
    Average sale value: ₦{avg_sale}
    Current stock level: {stock_level}

    Give a short practical insight about:
    - stock restocking
    - sales trend
    - possible financing readiness
    - business growth recommendation

    Keep it under 80 words.
    """

    response = model.generate_content(prompt)
    return response.text