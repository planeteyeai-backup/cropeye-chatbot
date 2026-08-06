# fast_intent_router.py

INTENT_KEYWORDS = {
    "en": {
        "field_score": ["field score", "field health score", "health score"],
        "crop_health_analysis": ["crop health", "health analysis", "health report", "how is my crop"],
        "map_view": ["map", "show me the field", "spatially", "where is", "field view"],
        "soil_moisture": ["soil moisture", "soil wetness", "moisture level", "moisture trend", "water in soil"],
        "irrigation_status": ["evapotranspiration", "et ", " et", "water loss", "plant water uptake", "water uptake", "irrigation status", "irrigation plan"],
        "irrigate_today": ["irrigate today", "irrigation schedule", "7 day", "seven day", "water plan", "how much water", "irrigate now"],
        "soil_analysis": ["soil quality", "npk", "nutrients", "fertility", "soil health", "soil analysis", "soil report", "npk report", "soil summary", "soil values", "soil data", "soil test", "soil test report"],
        "current_weather": ["current weather", "temperature today", "humidity today", "wind speed", "what's the weather"],
        "weather_forecast": ["forecast", "will it rain", "rain tomorrow", "weather next"],
        "fertilizer_advice": ["fertilizer", "fertiliser", "npk requirement", "fertilizer video", "fertilizer schedule"],
        "pest_risk": ["pest", "disease", "weed", "infestation", "insect"],
        "dashboard_summary": ["dashboard", "overview", "crop status", "yield", "brix", "sugar content", "sugar level", "stress", "biomass", "indices", "how's my farm", "how is my farm", "farm status", "dashboard summary", "farm summary", "overall summary", "plot summary", "general summary", "report summary"],
        "contact_user": ["contact field officer", "contact manager", "contact owner", "how to contact", "contact page"],
    },
    "hi": {
        "field_score": ["फील्ड स्कोर", "खेत स्कोर", "स्वास्थ्य स्कोर"],
        "crop_health_analysis": ["फसल स्वास्थ्य", "स्वास्थ्य विश्लेषण", "फसल कैसी है"],
        "map_view": ["नक्शा", "मानचित्र", "खेत का नक्शा", "मैप दिखाओ", "कहाँ है"],
        "soil_moisture": ["मिट्टी की नमी", "मिट्टी में नमी", "नमी स्तर", "नमी की प्रवृत्ति", "मिट्टी में पानी"],
        "irrigation_status": ["वाष्पोत्सर्जन", "ईटी", "पानी की हानि", "पौधे का पानी अवशोषण", "पानी अवशोषण", "सिंचाई स्थिति", "सिंचाई योजना"],
        "irrigate_today": ["आज सिंचाई करें", "सिंचाई अनुसूची", "7 दिन", "सात दिन", "पानी योजना", "कितना पानी चाहिए", "अभी सिंचाई करें"],
        "soil_analysis": ["मिट्टी की गुणवत्ता", "एनपीके", "पोषक तत्व", "उर्वरता", "मिट्टी स्वास्थ्य", "मिट्टी विश्लेषण", "मिट्टी रिपोर्ट", "एनपीके रिपोर्ट", "मिट्टी सारांश", "मिट्टी के मान", "मिट्टी डेटा", "मिट्टी परीक्षण", "मिट्टी परीक्षण रिपोर्ट"],
        "current_weather": ["आज का मौसम", "आज का तापमान", "आज की नमी", "हवा की गति", "मौसम कैसा है"],
        "weather_forecast": ["पूर्वानुमान", "बारिश होगी", "कल बारिश", "आगे का मौसम"],
        "fertilizer_advice": ["उर्वरक", "खाद", "एनपीके आवश्यकता", "उर्वरक वीडियो", "उर्वरक अनुसूची"],
        "pest_risk": ["कीट", "रोग", "खरपतवार", "संक्रमण", "कीड़े"],
        "dashboard_summary": ["डैशबोर्ड", "अवलोकन", "फसल की स्थिति", "उपज", "ब्रिक्स", "चीनी सामग्री", "चीनी स्तर", "तनाव", "बायोमास", "इंडेक्स", "मेरा खेत कैसा है", "खेत की स्थिति", "डैशबोर्ड सारांश", "खेत सारांश", "समग्र सारांश", "प्लॉट सारांश", "सामान्य सारांश", "रिपोर्ट सारांश"],
        "contact_user": ["फील्ड ऑफिसर से संपर्क करें", "मैनेजर से संपर्क करें", "मालिक से संपर्क करें", "कैसे संपर्क करें", "संपर्क पृष्ठ"],
    },
    "mr": {
        "field_score": ["फील्ड स्कोअर", "शेत स्कोअर", "आरोग्य स्कोअर"],
        "crop_health_analysis": ["पीक आरोग्य", "आरोग्य विश्लेषण", "आरोग्य अहवाल", "पीक कसे आहे"],
        "map_view": ["नकाशा", "शेताचा नकाशा", "मॅप दाखवा", "कुठे आहे"],
        "soil_moisture": ["मातीतील ओलावा", "जमिनीतील ओलावा", "ओलावा पातळी", "ओलावा कल", "मातीत पाणी"],
        "irrigation_status": ["बाष्पीभवन", "ईटी", "पाण्याचे नुकसान", "वनस्पती पाणी शोषण", "पाणी शोषण", "सिंचन स्थिती", "सिंचन योजना"],
        "irrigate_today": ["आज सिंचन करा", "सिंचन वेळापत्रक", "7 दिवस", "सात दिवस", "पाणी योजना", "किती पाणी लागेल", "आत्ता सिंचन करा"],
        "soil_analysis": ["मातीची गुणवत्ता", "एनपीके", "पोषक घटक", "सुपीकता", "माती आरोग्य", "माती विश्लेषण", "माती अहवाल", "एनपीके अहवाल", "माती सारांश", "मातीची मूल्ये", "माती डेटा", "माती चाचणी", "माती चाचणी अहवाल"],
        "current_weather": ["आजचे हवामान", "आजचे तापमान", "आजची आर्द्रता", "वाऱ्याचा वेग", "हवामान कसे आहे"],
        "weather_forecast": ["अंदाज", "पाऊस पडेल", "उद्या पाऊस", "पुढील हवामान"],
        "fertilizer_advice": ["खत", "खताची गरज", "एनपीके आवश्यकता", "खत व्हिडिओ", "खत वेळापत्रक"],
        "pest_risk": ["कीड", "रोग", "तण", "प्रादुर्भाव", "किडे"],
        "dashboard_summary": ["डॅशबोर्ड", "आढावा", "पिकाची स्थिती", "उत्पादन", "ब्रिक्स", "साखर सामग्री", "साखर पातळी", "ताण", "बायोमास", "इंडेक्स", "माझे शेत कसे आहे", "शेताची स्थिती", "डॅशबोर्ड सारांश", "शेत सारांश", "एकूण सारांश", "प्लॉट सारांश", "सामान्य सारांश", "अहवाल सारांश",],
        "contact_user": ["फील्ड ऑफिसरशी संपर्क करा", "मॅनेजरशी संपर्क करा", "मालकाशी संपर्क करा", "संपर्क कसा करावा", "संपर्क पृष्ठ"],
    },
    "kn": {
        "field_score": ["ಫೀಲ್ಡ್ ಸ್ಕೋರ್", "ಹೊಲ ಸ್ಕೋರ್", "ಆರೋಗ್ಯ ಸ್ಕೋರ್"],
        "crop_health_analysis": ["ಬೆಳೆ ಆರೋಗ್ಯ", "ಆರೋಗ್ಯ ವಿಶ್ಲೇಷಣೆ", "ಆರೋಗ್ಯ ವರದಿ", "ಬೆಳೆ ಹೇಗಿದೆ"],
        "map_view": ["ನಕ್ಷೆ", "ಹೊಲದ ನಕ್ಷೆ", "ಮ್ಯಾಪ್ ತೋರಿಸಿ", "ಎಲ್ಲಿದೆ"],
        "soil_moisture": ["ಮಣ್ಣಿನ ತೇವಾಂಶ", "ಭೂಮಿಯ ತೇವಾಂಶ", "ತೇವಾಂಶ ಮಟ್ಟ", "ತೇವಾಂಶ ಪ್ರವೃತ್ತಿ", "ಮಣ್ಣಿನಲ್ಲಿ ನೀರು"],
        "irrigation_status": ["ಆವಿಯಾಗುವಿಕೆ", "ಇಟಿ", "ನೀರಿನ ನಷ್ಟ", "ಸಸ್ಯ ನೀರು ಹೀರುವಿಕೆ", "ನೀರು ಹೀರುವಿಕೆ", "ನೀರಾವರಿ ಸ್ಥಿತಿ", "ನೀರಾವರಿ ಯೋಜನೆ"],
        "irrigate_today": ["ಇಂದು ನೀರಾವರಿ ಮಾಡಿ", "ನೀರಾವರಿ ವೇಳಾಪಟ್ಟಿ", "7 ದಿನ", "ಏಳು ದಿನ", "ನೀರಿನ ಯೋಜನೆ", "ಎಷ್ಟು ನೀರು ಬೇಕು", "ಈಗ ನೀರಾವರಿ ಮಾಡಿ"],
        "soil_analysis": ["ಮಣ್ಣಿನ ಗುಣಮಟ್ಟ", "ಎನ್‌ಪಿಕೆ", "ಪೋಷಕಾಂಶಗಳು", "ಫಲವತ್ತತೆ", "ಮಣ್ಣಿನ ಆರೋಗ್ಯ", "ಮಣ್ಣಿನ ವಿಶ್ಲೇಷಣೆ", "ಮಣ್ಣಿನ ವರದಿ", "ಎನ್‌ಪಿಕೆ ವರದಿ", "ಮಣ್ಣಿನ ಸಾರಾಂಶ", "ಮಣ್ಣಿನ ಮೌಲ್ಯಗಳು", "ಮಣ್ಣಿನ ದತ್ತಾಂಶ", "ಮಣ್ಣಿನ ಪರೀಕ್ಷೆ", "ಮಣ್ಣಿನ ಪರೀಕ್ಷಾ ವರದಿ"],
        "current_weather": ["ಇಂದಿನ ಹವಾಮಾನ", "ಇಂದಿನ ತಾಪಮಾನ", "ಇಂದಿನ ಆರ್ದ್ರತೆ", "ಗಾಳಿಯ ವೇಗ", "ಹವಾಮಾನ ಹೇಗಿದೆ"],
        "weather_forecast": ["ಮುನ್ಸೂಚನೆ", "ಮಳೆ ಬರುತ್ತದೆ", "ನಾಳೆ ಮಳೆ", "ಮುಂದಿನ ಹವಾಮಾನ"],
        "fertilizer_advice": ["ಗೊಬ್ಬರ", "ರಸಗೊಬ್ಬರ", "ಎನ್‌ಪಿಕೆ ಅವಶ್ಯಕತೆ", "ಗೊಬ್ಬರ ವೀಡಿಯೊ", "ಗೊಬ್ಬರ ವೇಳಾಪಟ್ಟಿ"],
        "pest_risk": ["ಕೀಟ", "ರೋಗ", "ಕಳೆ", "ಸೋಂಕು", "ಹುಳುಗಳು"],
        "dashboard_summary": ["ಡ್ಯಾಶ್‌ಬೋರ್ಡ್", "ಅವಲೋಕನ", "ಬೆಳೆ ಸ್ಥಿತಿ", "ಇಳುವರಿ", "ಬ್ರಿಕ್ಸ್", "ಸಕ್ಕರೆ ಅಂಶ", "ಸಕ್ಕರೆ ಮಟ್ಟ", "ಒತ್ತಡ", "ಜೀವರಾಶಿ", "ಸೂಚ್ಯಂಕ", "ನನ್ನ ಹೊಲ ಹೇಗಿದೆ", "ಹೊಲದ ಸ್ಥಿತಿ", "ಡ್ಯಾಶ್‌ಬೋರ್ಡ್ ಸಾರಾಂಶ", "ಹೊಲ ಸಾರಾಂಶ", "ಒಟ್ಟಾರೆ ಸಾರಾಂಶ", "ಪ್ಲಾಟ್ ಸಾರಾಂಶ", "ಸಾಮಾನ್ಯ ಸಾರಾಂಶ", "ವರದಿ ಸಾರಾಂಶ"],
        "contact_user": ["ಫೀಲ್ಡ್ ಆಫೀಸರ್ ಸಂಪರ್ಕಿಸಿ", "ಮ್ಯಾನೇಜರ್ ಸಂಪರ್ಕಿಸಿ", "ಮಾಲೀಕರ ಸಂಪರ್ಕಿಸಿ", "ಹೇಗೆ ಸಂಪರ್ಕಿಸುವುದು", "ಸಂಪರ್ಕ ಪುಟ"],
    },
}

INTENT_CHECK_ORDER = [
    "field_score",
    "crop_health_analysis",
    "irrigate_today",
    "irrigation_status",
    "soil_moisture",
    "soil_analysis",
    "map_view",
    "current_weather",
    "weather_forecast",
    "fertilizer_advice",
    "pest_risk",
    "contact_user",
    "dashboard_summary",
]

QUERY_TYPE_WORDS = {
    "en": {
        "dashboard_summary": {
            "yield_info": ["yield", "production", "tonnage"],
            "sugar_content_check": ["brix", "sugar", "sweetness"],
            "stress_check": ["stress", "critical"],
            "biomass_check": ["biomass"],
            "indices_check": ["indices", "ndvi", "ndre", "msavi"],
            "recovery_rate_check": ["recovery"],
            "crop_status_check": ["crop status", "status", "stage", "plantation"],
        },
        "map_view": {
            "soil_moisture_map": ["soil moisture", "moisture", "wetness"],
            "water_uptake_map": ["water uptake", "uptake", "water"],
            "growth_map": ["growth", "vegetation"],
            "pest_map": ["pest", "disease", "weed"],
        },
    },
    "hi": {
        "dashboard_summary": {
            "yield_info": ["उपज", "उत्पादन"],
            "sugar_content_check": ["ब्रिक्स", "चीनी", "मिठास"],
            "stress_check": ["तनाव", "गंभीर"],
            "biomass_check": ["बायोमास"],
            "indices_check": ["इंडेक्स", "एनडीवीआई"],
            "recovery_rate_check": ["रिकवरी"],
            "crop_status_check": ["फसल की स्थिति", "स्थिति", "अवस्था", "रोपण"],
        },
        "map_view": {
            "soil_moisture_map": ["मिट्टी की नमी", "नमी"],
            "water_uptake_map": ["पानी अवशोषण", "पानी"],
            "growth_map": ["वृद्धि", "वनस्पति"],
            "pest_map": ["कीट", "रोग", "खरपतवार"],
        },
    },
    "mr": {
        "dashboard_summary": {
            "yield_info": ["उत्पादन"],
            "sugar_content_check": ["ब्रिक्स", "साखर", "गोडवा"],
            "stress_check": ["ताण", "गंभीर"],
            "biomass_check": ["बायोमास"],
            "indices_check": ["इंडेक्स", "एनडीव्हीआय"],
            "recovery_rate_check": ["रिकव्हरी"],
            "crop_status_check": ["पिकाची स्थिती", "स्थिती", "अवस्था", "लागवड"],
        },
        "map_view": {
            "soil_moisture_map": ["मातीतील ओलावा", "ओलावा"],
            "water_uptake_map": ["पाणी शोषण", "पाणी"],
            "growth_map": ["वाढ", "वनस्पती"],
            "pest_map": ["कीड", "रोग", "तण"],
        },
    },
    "kn": {
        "dashboard_summary": {
            "yield_info": ["ಇಳುವರಿ", "ಉತ್ಪಾದನೆ"],
            "sugar_content_check": ["ಬ್ರಿಕ್ಸ್", "ಸಕ್ಕರೆ"],
            "stress_check": ["ಒತ್ತಡ", "ಗಂಭೀರ"],
            "biomass_check": ["ಜೀವರಾಶಿ"],
            "indices_check": ["ಸೂಚ್ಯಂಕ", "ಎನ್‌ಡಿವಿಐ"],
            "recovery_rate_check": ["ರಿಕವರಿ"],
            "crop_status_check": ["ಬೆಳೆ ಸ್ಥಿತಿ", "ಸ್ಥಿತಿ", "ಹಂತ", "ನಾಟಿ"],
        },
        "map_view": {
            "soil_moisture_map": ["ಮಣ್ಣಿನ ತೇವಾಂಶ", "ತೇವಾಂಶ"],
            "water_uptake_map": ["ನೀರು ಹೀರುವಿಕೆ", "ನೀರು"],
            "growth_map": ["ಬೆಳವಣಿಗೆ", "ಸಸ್ಯವರ್ಗ"],
            "pest_map": ["ಕೀಟ", "ರೋಗ", "ಕಳೆ"],
        },
    },
}


def fast_match_intent(message: str, language: str = "en") -> dict | None:
    lang = language if language in INTENT_KEYWORDS else "en"
    lang_map = INTENT_KEYWORDS[lang]
    message_lower = message.lower().strip()

    for intent in INTENT_CHECK_ORDER:
        keywords = lang_map.get(intent, [])
        if any(kw.lower() in message_lower for kw in keywords):
            query_type = None
            qt_rules = QUERY_TYPE_WORDS.get(lang, {}).get(intent)

            if qt_rules:
                for qtype, words in qt_rules.items():
                    if any(w.lower() in message_lower for w in words):
                        query_type = qtype
                        break
                if not query_type:
                    query_type = "crop_status_check" if intent == "dashboard_summary" else "growth_map"

            return {"intent": intent, "query_type": query_type}
    return None