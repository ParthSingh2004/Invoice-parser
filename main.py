from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
import google.generativeai as genai
import json
import os
from dotenv import load_dotenv

# ---------------- CONFIGURATION ----------------
# Load the variables from the .env file into your environment
load_dotenv()

# Safely fetch the key
API_KEY = os.getenv("GEMINI_API_KEY") 

# Check if the key exists and isn't a placeholder
if not API_KEY or API_KEY == "YOUR_GEMINI_API_KEY_HERE":
    raise ValueError("No valid API key found. Please check your .env file and ensure GEMINI_API_KEY is set.")

genai.configure(api_key=API_KEY)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------- GEMINI EXTRACTION ----------------
def extract_with_gemini(file_bytes, mime_type):
    # Updated to use the active gemini-2.5-flash model
    model = genai.GenerativeModel('gemini-2.5-flash')

    # The prompt explicitly defines the JSON schema we expect back
    prompt = """
    You are an expert OCR and data extraction system. Look at the attached invoice/receipt image or PDF.
    Extract the requested details and return them strictly as a JSON object matching this exact schema:
    {
        "vendor_name": "String (Name of the business, ignore slogans)",
        "invoice_number": "String or 'Not Found'",
        "invoice_date": "String or 'Not Found' (Format: DD/MM/YYYY if possible)",
        "gstin": "String or 'Not Found'",
        "subtotal": "String or 'Not Found' (Numbers only, no currency symbols)",
        "cgst": "String or 'Not Found' (Numbers only)",
        "sgst": "String or 'Not Found' (Numbers only)",
        "total_amount": "String or 'Not Found' (Numbers only)",
        "items": [
            {
                "quantity": "String",
                "description": "String",
                "amount": "String (Numbers only)"
            }
        ]
    }
    Important rules: 
    - Ignore stray OCR artifacts like '2', '?', or '%' that might be substituting for currency symbols (like ₹).
    - If a field is not present on the invoice, output 'Not Found'.
    - Ensure all numbers are clean strings without commas if possible.
    -Confirm the total once by adding all the cost of each item
    """

    # Package the file for the Gemini API
    document_part = {
        "mime_type": mime_type,
        "data": file_bytes
    }

    try:
        # generation_config forces the model to strictly output valid JSON
        response = model.generate_content(
            [prompt, document_part],
            generation_config={"response_mime_type": "application/json"}
        )
        
        # Convert the JSON string returned by Gemini into a Python dictionary
        structured_data = json.loads(response.text)
        return structured_data

    except Exception as e:
        return {"error": f"Gemini API failed: {str(e)}"}

# ---------------- API ENDPOINTS ----------------
@app.get("/")
def home():
    return {"message": "Gemini Invoice Extraction API is Running!"}

@app.post("/upload-invoice/")
async def upload_invoice(file: UploadFile = File(...)):
    contents = await file.read()
    
    # 1. Determine safe mime type for Gemini
    mime_type = file.content_type
    filename = file.filename.lower()
    
    if not mime_type or mime_type not in ["image/jpeg", "image/png", "application/pdf"]:
        if filename.endswith(".pdf"):
            mime_type = "application/pdf"
        elif filename.endswith(".png"):
            mime_type = "image/png"
        elif filename.endswith((".jpg", ".jpeg")):
            mime_type = "image/jpeg"
        else:
            return {
                "status": "error", 
                "message": "Unsupported file type. Please upload PDF, PNG, or JPEG."
            }

    extracted_data = extract_with_gemini(contents, mime_type)

    if "error" in extracted_data:
         return {
            "status": "error",
            "message": extracted_data["error"]
        }

    
    return {
        "status": "success",
        "file_type": mime_type,
        "structured_data": extracted_data
    }

from pydantic import BaseModel

# --- TALLY SYSTEM ---
# For a production app, you would save this in a database. 
# For now, we will use a simple in-memory variable.
running_total = 0.0

class TallyRequest(BaseModel):
    amount: float

@app.get("/tally/")
def get_tally():
    return {"current_tally": running_total}

@app.post("/tally/add/")
def add_to_tally(req: TallyRequest):
    global running_total
    running_total += req.amount
    return {"status": "success", "current_tally": running_total}

@app.post("/tally/reset/")
def reset_tally():
    global running_total
    running_total = 0.0
    return {"status": "success", "current_tally": running_total}