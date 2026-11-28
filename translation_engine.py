"""Offline translation engine (IndicTrans2). Shared by cli.py and gui.py."""

# Import required libraries
import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
from IndicTransToolkit.processor import IndicProcessor


# Constants for offline models
# 200M models are faster and require less RAM for offline use
INDIC_EN_MODEL = "ai4bharat/indictrans2-indic-en-dist-200M"
EN_INDIC_MODEL = "ai4bharat/indictrans2-en-indic-dist-200M"
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

class OfflineTranslator:
    def __init__(self):
        print(f"Loading models on {DEVICE}...")
        
        # Initialize Processor
        self.ip = IndicProcessor(inference=True)
        
        # Load Indic -> English Model
        self.tokenizer_indic_en = AutoTokenizer.from_pretrained(INDIC_EN_MODEL, trust_remote_code=True)
        self.model_indic_en = AutoModelForSeq2SeqLM.from_pretrained(INDIC_EN_MODEL, trust_remote_code=True).to(DEVICE)
        
        # Load English -> Indic Model
        self.tokenizer_en_indic = AutoTokenizer.from_pretrained(EN_INDIC_MODEL, trust_remote_code=True)
        self.model_en_indic = AutoModelForSeq2SeqLM.from_pretrained(EN_INDIC_MODEL, trust_remote_code=True).to(DEVICE)

        self.model_indic_en.eval()
        self.model_en_indic.eval()
        
        self.lang_codes = {
            "english": "eng_Latn",
            "hindi": "hin_Deva",
            "tamil": "tam_Taml",
            "telugu": "tel_Telu",
            "bengali": "ben_Beng",
            "marathi": "mar_Deva",
            "gujarati": "guj_Gujr",
            "punjabi": "pan_Guru",
            "kannada": "kan_Knda",
            "malayalam": "mal_Mlym",
            "odia": "ory_Orya",
            "assamese": "asm_Beng",
            "urdu": "urd_Arab",
            "nepali": "npi_Deva",
            "sanskrit": "san_Deva",
            "maithili": "mai_Deva"
        }

        self.supported_langs = set(self.lang_codes.values())  

    def get_supported_languages(self):
        """
        Returns a dict: {Language Name: Language Code}
        """
        return self.lang_codes

    def _run_inference(self, text, src, tgt, model, tokenizer):
        # 1. Preprocess: This formats the string to include the correct tags
        # and avoids the "Invalid source language tag" error
        batch = self.ip.preprocess_batch([text], src_lang=src, tgt_lang=tgt)
        
        # 2. Tokenize
        inputs = tokenizer(
            batch, 
            return_tensors="pt", 
            padding=True, 
            truncation=True
        ).to(DEVICE)
        
        # 3. Generate
        with torch.no_grad():
            generated_tokens = model.generate(
                **inputs, 
                max_length=256, 
                num_beams=5, 
                use_cache=False
            )
        
        # 4. Postprocess: Decodes and cleans the output
        decoded = tokenizer.batch_decode(generated_tokens, skip_special_tokens=True)
        return self.ip.postprocess_batch(decoded, lang=tgt)[0]
    
    def _normalize_lang(self, lang):
        # If already a code, return as-is
        if lang in self.supported_langs:
            return lang

        # If it's a name, convert to code
        if lang in self.lang_codes:
            return self.lang_codes[lang]

        raise ValueError(f"Unsupported language: {lang}")


    def translate(self, text, src_lang, tgt_lang):
        # Validate language codes (case-sensitive)
        src_lang = self._normalize_lang(src_lang)
        tgt_lang = self._normalize_lang(tgt_lang)

        if src_lang not in self.supported_langs:
            raise ValueError(f"Unsupported source language: {src_lang}")
    
        if tgt_lang not in self.supported_langs:
            raise ValueError(f"Unsupported target language: {tgt_lang}")
    
        # Case 1: Indic -> English
        if tgt_lang == "eng_Latn" and src_lang != "eng_Latn":
            return self._run_inference(
                text,
                src_lang,
                "eng_Latn",
                self.model_indic_en,
                self.tokenizer_indic_en
            )
    
        # Case 2: English -> Indic
        if src_lang == "eng_Latn" and tgt_lang != "eng_Latn":
            return self._run_inference(
                text,
                "eng_Latn",
                tgt_lang,
                self.model_en_indic,
                self.tokenizer_en_indic
            )
    
        # Case 3: Indic -> Indic (pivot through English)
        if src_lang != "eng_Latn" and tgt_lang != "eng_Latn":
            # Step A: Indic -> English
            intermediate_en = self._run_inference(
                text,
                src_lang,
                "eng_Latn",
                self.model_indic_en,
                self.tokenizer_indic_en
            )
    
            # Step B: English -> Indic
            return self._run_inference(
                intermediate_en,
                "eng_Latn",
                tgt_lang,
                self.model_en_indic,
                self.tokenizer_en_indic
            )
    
        # Case 4: Same source and target (should not happen via CLI)
        return text


if __name__ == "__main__":
    translator = OfflineTranslator()
    
    # Test 1: Hindi to English
    # print("Hindi -> English:", translator.translate("आप कैसे हैं?", "hindi", "english"))
    
    # Test 2: Hindi to Tamil (Pivoting automatically)
    # print("Hindi -> Tamil:", translator.translate("नमस्ते, आप कैसे हैं?", "hindi", "tamil"))