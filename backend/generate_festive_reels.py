#!/usr/bin/env python3
"""
SADAHAQ FESTIVAL REEL GENERATOR
Creates 60-second Happy Diwali & Chhath Puja personalized campaign videos
for Saathi workforce from Bihar and other states, mapped by native tehsils and dialects.
"""

import os
import sys
import subprocess
import time
from PIL import Image, ImageDraw, ImageFont
from gtts import gTTS

sys.path.append('/opt/saathicyberscape-backend')
from database import get_db_cursor

OUTPUT_DIR = "/var/www/advertising.sadahaq.online/videos/saathi_diwali_chhath"
os.makedirs(OUTPUT_DIR, exist_ok=True)

FONT_PATH = "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf"
if not os.path.exists(FONT_PATH):
    FONT_PATH = "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"

CAMPAIGNS = [
    {
        "key": "diwali_chhath_maithili_madhubani_darbhanga",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठि पूजा महापर्व",
        "festival_name_en": "Happy Diwali & Chhath Puja Mahaparv",
        "district": "Madhubani",
        "tehsils": [
            "Madhubani Sadar", "Benipatti", "Jhanjharpur", "Phulparas",
            "Rajnagar", "Darbhanga Sadar", "Biraul", "Baheri", "Benipur",
            "Rosera", "Samastipur Sadar"
        ],
        "language": "Maithili",
        "language_hi": "मैथिली",
        "title_hi": "मिथिलांचल साथी दीपोत्सव एवं छठि पूजा महापर्व रील",
        "title_en": "Mithilanchal Saathi Diwali & Chhath Puja Mahaparv Reel",
        "region_label_hi": "मिथिलांचल (मधुबनी • दरभंगा • समस्तीपुर)",
        "script_hi": "जय छठी मइया! मिथिला के पावन भूमि—मधुबनी, दरभंगा, झंझारपुर, बेनीपट्टी आ समस्तीपुर के हमर सब साथी भाई-बहिन के दीपावली आ छठि पूजा के गात भरि मंगलकामना! दूर परदेस हरियाणा साइबरस्केप—डीएलएफ, गोल्फ कोर्स, उद्योग विहार आ साइबर सिटी मे अहाँक कठिन मेहनत, पेंट्री, हाउसकीपिंग, सुरक्षा आ मेंटेनेंस मे जे समर्पण छै, ओकरा साडा हक आ पूरा देश नमन करैत अछि। अहाँक पसीना सं ई इमारत जगमगा रहल अछि। ई दीपोत्सव आ छठि मइया के असीम कृपा सं अहाँक परिवार मे सुख, शांति, समृद्धि आ आरोग्यक प्रकाश फैलौ। साडा हक अहाँक अधिकार, मान-सम्मान आ सुरक्षा के लेल सदैव तत्पर अछि। छठि मइया अहाँक सब मनोकामना पूर्ण करथि! प्रणाम!",
        "script_en": "Happy Diwali and Chhath Puja greetings to all our Saathi frontline workers from Mithilanchal, Madhubani, Darbhanga and Samastipur serving across Haryana CyberScape. Sada Haq salutes your hard work, dignity and rights."
    },
    {
        "key": "diwali_chhath_bhojpuri_siwan_chhapra_bhojpur",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठ महापर्व",
        "festival_name_en": "Happy Diwali & Chhath Puja Mahaparv",
        "district": "Siwan",
        "tehsils": [
            "Siwan Sadar", "Maharajganj", "Mairwa", "Chhapra Sadar",
            "Marhaura", "Sonpur", "Ara Sadar", "Jagdishpur", "Piro",
            "Sasaram", "Dehri", "Buxar Sadar", "Gopalganj Sadar"
        ],
        "language": "Bhojpuri",
        "language_hi": "भोजपुरी",
        "title_hi": "भोजपुरी माटी साथी दीपावली एवं छठ महापर्व रील",
        "title_en": "Bhojpuri Mati Saathi Diwali & Chhath Puja Reel",
        "region_label_hi": "भोजपुर-सारण (सीवान • छपरा • आरा • रोहतास)",
        "script_hi": "प्रणाम! जय छठी माई! सीवान, छपरा, आरा, रोहतास आ बक्सर के माटी से आइल हमार सब साथी भाई लोगन के दीपावली आ आस्था के महापर्व डाला छठ के गाड़ा-गाड़ा बधाई! हरियाणा साइबरस्केप के हर बिल्डिंग, गेट, पेंट्री आ फ्लोर पर रउवा सभ के कठिन परिश्रम आ ईमानदारी के साडा हक सलाम करत बा। अपना घर-परिवार आ गाँव से दूर रहियो के रउवा आपन माटी के संस्कार आ गौरव जिन्दा रखले बानी। छठी मइया के अरघ आ दीवाली के दीप से रउवा जिनगी में खुशहाली आ तरक्की के अंजोर फैलो। साडा हक हर मोड़ पर रउवा हक आ मान-सम्मान खातिर खड़ा बा। जय छठी मइया! जय बिहार!",
        "script_en": "Warm Diwali and Chhath Puja greetings to all Saathi workers hailing from Siwan, Chhapra, Ara and Rohtas serving Haryana CyberScape. Sada Haq stands firmly with your dignity and rights."
    },
    {
        "key": "diwali_chhath_magahi_patna_gaya_nalanda",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठ पूजा महापर्व",
        "festival_name_en": "Happy Diwali & Chhath Puja Mahaparv",
        "district": "Patna",
        "tehsils": [
            "Patna Sadar", "Danapur", "Barh", "Masaurhi", "Gaya Sadar",
            "Bodh Gaya", "Sherghati", "Tekari", "Bihar Sharif", "Rajgir",
            "Hilsa", "Nawada Sadar", "Rajauli"
        ],
        "language": "Magahi",
        "language_hi": "मगही",
        "title_hi": "मगध गौरव साथी दीपोत्सव एवं छठ पूजा विशेष रील",
        "title_en": "Magadh Gaurav Saathi Diwali & Chhath Puja Special Reel",
        "region_label_hi": "मगध प्रमंडल (पटना • गया • नालंदा • नवादा)",
        "script_hi": "जोहार! जय छठी मइया! मगध के पावन धरती—पटना, गया, नालंदा आ नवादा के हमर सब साथी भाई-बहिन के दीपावली आ लोक आस्था के महापर्व छठ पूजा के ढेर-ढेर शुभकामना! हरियाणा साइबरस्केप में दिन-रात एक करके सेवा करे वाला हमर हर साथी भाई—सिक्योरिटी गार्ड, हाउसकीपिंग, पेंट्री आ तकनीशियन—अहाँक योगदान अनमोल हे। परदेस में रहके भी आपन परंपरा के जोगावे वाला हर साथी के साडा हक अभिनंदन करै हे। भगवान सूर्य आ छठी मइया अहाँक परिवार पर सुख, शांति आ समृद्धि के वर्षा करथिन। साडा हक अहाँक अधिकार के पक्का पहरेदार हे। शुभ दीपावली आ मंगलमय छठ पूजा!",
        "script_en": "Best festive wishes for Diwali and Chhath Puja to our Magadh Saathi workers from Patna, Gaya and Nalanda working across Haryana CyberScape. Sada Haq honors your dedication."
    },
    {
        "key": "diwali_chhath_angika_bhagalpur_munger",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठि माई महापर्व",
        "festival_name_en": "Happy Diwali & Chhath Puja Mahaparv",
        "district": "Bhagalpur",
        "tehsils": [
            "Bhagalpur Sadar", "Kahalgaon", "Naugachia", "Sultanganj",
            "Banka Sadar", "Amarpur", "Munger Sadar", "Jamalpur", "Jamui Sadar"
        ],
        "language": "Angika",
        "language_hi": "अंगिका",
        "title_hi": "अंग प्रदेश साथी दीपावली एवं छठि माई महापर्व रील",
        "title_en": "Ang Pradesh Saathi Diwali & Chhath Puja Mahaparv Reel",
        "region_label_hi": "अंग प्रदेश (भागलपुर • मुंगेर • बांका • जमुई)",
        "script_hi": "प्रणाम! जय छठी माई! अंग महाजनपद, भागलपुर, मुंगेर आ बांका के हमरा सब साथी भाई-बहिन के दीपावली आ डाला छठ महापर्व के खूब-खूब बधाई! हरियाणा साइबरस्केप के आधुनिक ऑफिस आ टावर में अहाँक लगन, अनुशासन आ सेवा भाव से हम सब गौरवान्वित छियै। अपना घर-आँगन से दूर रहके भी जे कर्तव्य अहाँ निभैय रहल छियै, ओकरा साडा हक सलाम करै छै। छठि मइया के पवित्र अरघ आ दीपोत्सव के उजाला अहाँक जिनगी में सफलता, सुख आ खुशहाली लाबै। साडा हक अहाँक रोजी-रोटी, गरिमा आ सुरक्षा के पूरा ख्याल रखै छै। जय छठी माई! हर-हर महादेव!",
        "script_en": "Warmest Diwali and Chhath Puja greetings to all Saathi workers from Anga region, Bhagalpur and Munger serving across Haryana CyberScape."
    },
    {
        "key": "diwali_chhath_bajjika_muzaffarpur_vaishali",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठ पूजा महापर्व",
        "festival_name_en": "Happy Diwali & Chhath Puja Mahaparv",
        "district": "Muzaffarpur",
        "tehsils": [
            "Muzaffarpur Sadar", "Kanti", "Motipur", "Sakra", "Hajipur Sadar",
            "Lalganj", "Mahua", "Motihari Sadar", "Bettiah Sadar", "Sheohar Sadar"
        ],
        "language": "Bajjika",
        "language_hi": "बज्जिका",
        "title_hi": "बज्जिका तिरहुत साथी दीपोत्सव एवं छठि बरत रील",
        "title_en": "Bajjika Tirhut Saathi Diwali & Chhath Puja Reel",
        "region_label_hi": "तिरहुत-बज्जिकांचल (मुजफ्फरपुर • वैशाली • चंपारण)",
        "script_hi": "जय छठी माई! तिरहुत प्रमंडल, मुजफ्फरपुर, वैशाली आ चंपारण के हमर सब कर्मठ साथी भाई-बहिन के दीपावली आ लोक आस्था के पावन परब छठ पूजा के हार्दिक बधाई! हरियाणा साइबरस्केप के धरती पर अहाँक मेहनत के पसीना साडा हक के गौरव बढ़ा रहल बा। पेंट्री, हाउसकीपिंग, सुरक्षा गार्ड आ तकनीशियन के रूप में अहाँक सेवा अतुलनीय बा। छठी मइया से इहे प्रार्थना बा कि अहाँक परिवार हमेशा स्वस्थ, संपन्न आ खुशहाल रहे। परदेस में अहाँ अकेला नइखीं, साडा हक मंच हमेशा अहाँक साथ खड़ा बा। दीपावली आ छठ महापर्व के ढेरी-ढेरी शुभकामना!",
        "script_en": "Diwali and Chhath Puja festival blessings to all Saathi workers from Tirhut and Bajjika regions including Muzaffarpur and Vaishali working in CyberScape."
    },
    {
        "key": "diwali_chhath_all_bihar_pan_india_saathi",
        "festival_type": "diwali_and_chhath",
        "festival_name_hi": "दीपावली एवं छठ महापर्व (अखिल भारतीय)",
        "festival_name_en": "Pan-India Saathi Diwali & Chhath Puja Mahaparv",
        "district": "All Districts",
        "tehsils": [
            "Patna", "Gaya", "Muzaffarpur", "Darbhanga", "Bhagalpur", "Purnia",
            "Siwan", "Saran", "Rohtas", "Madhubani", "All Bihar Tehsils"
        ],
        "language": "Hindi",
        "language_hi": "हिंदी/बिहारी",
        "title_hi": "अखिल भारतीय साथी प्रवासी कामगार दीपावली एवं छठ महापर्व राष्ट्रगान रील",
        "title_en": "Pan-India Migrant Saathi Diwali & Chhath Puja Anthem Reel",
        "region_label_hi": "समस्त बिहार एवं अखिल भारतीय प्रवासी साथी",
        "script_hi": "जय छठी मइया! शुभ दीपावली! हरियाणा साइबरस्केप में कार्यरत समस्त बिहार एवं भारतवर्ष के प्रवासी साथी कामगारों को दीपोत्सव एवं लोक आस्था के महापर्व छठ पूजा की हार्दिक शुभकामनाएँ! अपने गाँव-घर, माता-पिता और खेत-खलिहान से दूर रहकर साइबर सिटी के विकास में अपना पसीना बहाने वाले हमारे हर साथी भाई-बहन को साडा हक मंच नमन करता है। आपकी लगन से यह शहर चलता है। छठी मइया और दीपोत्सव की पावन ज्योति आपके जीवन में सम्मान, अधिकार और समृद्धि का नया प्रकाश लाए। साडा हक आपके अधिकारों की ढाल है। आप सभी को छठ महापर्व की अशेष शुभकामनाएँ!",
        "script_en": "Pan-India celebration reel for all migrant Saathi workers from Bihar and across India celebrating Diwali and Chhath Puja in Haryana CyberScape."
    }
]

def create_slide_image(campaign, slide_idx, output_path):
    width, height = 720, 1280
    bg = Image.new('RGB', (width, height), color=(44, 24, 16)) # #2C1810 Warm Brown
    draw = ImageDraw.Draw(bg)

    # Gradient overlay emulation
    for y in range(height):
        r = int(44 + (y / height) * 60)
        g = int(24 + (y / height) * 20)
        b = int(16 + (y / height) * 10)
        draw.line([(0, y), (width, y)], fill=(min(r, 200), min(g, 90), min(b, 50)))

    # Decorative Gold border
    draw.rectangle([(20, 20), (width - 20, height - 20)], outline=(212, 175, 55), width=3)
    draw.rectangle([(28, 28), (width - 28, height - 28)], outline=(184, 148, 31), width=1)

    f_large = ImageFont.truetype(FONT_PATH, 38)
    f_mid = ImageFont.truetype(FONT_PATH, 28)
    f_sub = ImageFont.truetype(FONT_PATH, 22)
    f_small = ImageFont.truetype(FONT_PATH, 18)

    # Top Brand Header
    draw.rectangle([(40, 50), (width - 40, 110)], fill=(30, 16, 10), outline=(212, 175, 55), width=2)
    draw.text((width // 2, 80), "🦁 SADAHAQ • साथी साइबरस्केप विज्ञापन", font=f_sub, fill=(245, 237, 224), anchor="mm")

    # Festival Badge Pill
    draw.rounded_rectangle([(80, 130), (width - 80, 185)], radius=20, fill=(200, 90, 50), outline=(212, 175, 55), width=2)
    draw.text((width // 2, 158), "🪔 शुभ दीपावली एवं छठ महापर्व ☀️", font=f_sub, fill=(255, 248, 240), anchor="mm")

    # Region / Dialect Badge
    draw.rounded_rectangle([(100, 205), (width - 100, 255)], radius=15, fill=(25, 125, 9), outline=(212, 175, 55), width=1)
    dialect_str = f"🗣️ {campaign['language_hi']} भाषा संस्करण | {campaign['region_label_hi']}"
    draw.text((width // 2, 230), dialect_str, font=f_small, fill=(255, 253, 249), anchor="mm")

    # Center Content based on slide
    if slide_idx == 0:
        draw.text((width // 2, 380), "✨ महापर्व विशेष शुभकामना ✨", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 450), "हरियाणा साइबरस्केप के हमारे", font=f_large, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 510), "कर्मठ साथी भाइयों के नाम", font=f_large, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 590), "पेंट्री • हाउसकीपिंग • सुरक्षा गार्ड • एम.एस.टी.", font=f_sub, fill=(245, 237, 224), anchor="mm")
        draw.rectangle([(120, 640), (width - 120, 644)], fill=(212, 175, 55))
        draw.text((width // 2, 700), f"मूल गृह क्षेत्र: {campaign['region_label_hi']}", font=f_mid, fill=(255, 215, 0), anchor="mm")
        draw.text((width // 2, 770), "परदेस में भी अपनी माटी का सम्मान", font=f_sub, fill=(255, 248, 240), anchor="mm")
        draw.text((width // 2, 830), "साडा हक आपके अधिकारों का सच्चा प्रहरी है", font=f_sub, fill=(200, 90, 50), anchor="mm")

    elif slide_idx == 1:
        draw.text((width // 2, 360), f"📍 तहसील एवं जिला समर्पण", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 420), f"{campaign['district']} एवं समीपवर्ती तहसीलें", font=f_large, fill=(255, 255, 255), anchor="mm")
        tehsil_lines = ", ".join(campaign["tehsils"][:6])
        draw.text((width // 2, 500), tehsil_lines, font=f_sub, fill=(245, 237, 224), anchor="mm")
        tehsil_lines_2 = ", ".join(campaign["tehsils"][6:11])
        if tehsil_lines_2:
            draw.text((width // 2, 545), tehsil_lines_2, font=f_sub, fill=(245, 237, 224), anchor="mm")
        draw.rounded_rectangle([(60, 610), (width - 60, 840)], radius=15, fill=(35, 18, 12), outline=(212, 175, 55), width=2)
        draw.text((width // 2, 660), f"« {campaign['language_hi']} में संदेश »", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 720), "छठी मइया के अरघ आ दीवाली के दीप से", font=f_sub, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 770), "रउवा जिनगी में खुशहाली के अंजोर फैलो!", font=f_sub, fill=(245, 237, 224), anchor="mm")

    elif slide_idx == 2:
        draw.text((width // 2, 360), "🛡️ साडा हक • श्रम सम्मान", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 420), "समय पर वेतन • गरिमा • सुरक्षा", font=f_large, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 490), "साइबर सिटी के विकास की रीढ़ हैं हमारे साथी", font=f_sub, fill=(245, 237, 224), anchor="mm")
        draw.rounded_rectangle([(60, 560), (width - 60, 780)], radius=15, fill=(20, 60, 10), outline=(212, 175, 55), width=2)
        draw.text((width // 2, 610), "✨ आपके अधिकार • आपकी आवाज ✨", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 670), "• न्यूनतम वेतन एवं पीएफ/ईएसआई सुरक्षा", font=f_sub, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 720), "• सम्मानजनक कार्यस्थल एवं त्योहार भत्ते", font=f_sub, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 830), "साडा हक आपके अधिकारों की ढाल है", font=f_mid, fill=(212, 175, 55), anchor="mm")

    elif slide_idx == 3:
        draw.text((width // 2, 360), "☀️ छठी मइया का पावन आशीष ☀️", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 420), "उगते और डूबते सूर्य को नमन", font=f_large, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 490), "कठिन व्रत • पवित्रता • लोक आस्था", font=f_sub, fill=(245, 237, 224), anchor="mm")
        draw.rounded_rectangle([(60, 560), (width - 60, 800)], radius=15, fill=(40, 20, 15), outline=(212, 175, 55), width=2)
        draw.text((width // 2, 620), f"« {campaign['region_label_hi']} »", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 680), "घर से दूर रहकर भी परंपरा का मान", font=f_sub, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 740), "छठी मइया आपके परिवार को खुशहाल रखें", font=f_sub, fill=(245, 237, 224), anchor="mm")
        draw.text((width // 2, 840), "जय छठी मइया! जय बिहार!", font=f_large, fill=(212, 175, 55), anchor="mm")

    else:
        draw.text((width // 2, 360), "🦁 साडा हक विज्ञापन मंच 🦁", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 430), "अपने संस्थान के साथियों के लिए", font=f_large, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 490), "व्यक्तिगत 60s रील अभी बुक करें!", font=f_large, fill=(212, 175, 55), anchor="mm")
        draw.rounded_rectangle([(80, 560), (width - 80, 760)], radius=15, fill=(30, 16, 10), outline=(212, 175, 55), width=2)
        draw.text((width // 2, 610), "🎯 तहसीलवार कस्टमाइज्ड वीडियो", font=f_mid, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 665), "ब्लूस्प्रिंग • सिक्योरिटास • साइबरस्केप स्पॉन्सर्ड", font=f_sub, fill=(255, 255, 255), anchor="mm")
        draw.text((width // 2, 715), "https://advertisement.sadahaq.online/", font=f_small, fill=(212, 175, 55), anchor="mm")
        draw.text((width // 2, 820), "साडा हक — हमारा अधिकार, हमारा सम्मान!", font=f_mid, fill=(255, 255, 255), anchor="mm")

    # Bottom Footer
    draw.rectangle([(40, height - 120), (width - 40, height - 50)], fill=(30, 16, 10), outline=(212, 175, 55), width=1)
    draw.text((width // 2, height - 85), "साडा हक विज्ञापन मंच | https://advertisement.sadahaq.online/", font=f_small, fill=(245, 237, 224), anchor="mm")

    bg.save(output_path, quality=95)
    return output_path

def generate_video(campaign):
    print(f"\n==========================================")
    print(f"🎬 Processing: {campaign['key']}")
    print(f"==========================================")
    
    key = campaign["key"]
    work_dir = f"/tmp/reel_{key}"
    os.makedirs(work_dir, exist_ok=True)

    # 1. Generate 5 slides (12 seconds each = 60s total)
    slide_paths = []
    for i in range(5):
        s_path = f"{work_dir}/slide_{i}.png"
        create_slide_image(campaign, i, s_path)
        slide_paths.append(s_path)

    # Save thumbnail poster
    poster_path = f"{OUTPUT_DIR}/poster_{key}.jpg"
    shutil_img = Image.open(slide_paths[0])
    shutil_img.save(poster_path, quality=90)
    print(f"✓ Poster created: {poster_path}")

    # 2. Generate Narration Audio using gTTS
    audio_tts_path = f"{work_dir}/narration.mp3"
    print("🎙️ Generating gTTS speech...")
    tts = gTTS(text=campaign["script_hi"], lang="hi", slow=False)
    tts.save(audio_tts_path)

    # 3. Create 60s background chime/ambient audio and mix with narration
    # We create a 60-second pleasant ambient audio track and mix with narration
    mixed_audio_path = f"{work_dir}/audio_60s.mp3"
    mix_cmd = [
        "ffmpeg", "-y",
        "-i", audio_tts_path,
        "-f", "lavfi", "-i", "sine=f=432:d=60", # subtle harmonic drone
        "-filter_complex",
        "[1:a]volume=0.08[amb];[0:a]volume=1.2[vox];[vox][amb]amix=inputs=2:duration=longest,apad=pad_dur=60[out]",
        "-map", "[out]",
        "-t", "60",
        mixed_audio_path
    ]
    subprocess.run(mix_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    # 4. Create 60-second video from 5 slides (12s each) + mixed audio
    # Using ffmpeg concat of slides with 12s per slide
    video_out_path = f"{OUTPUT_DIR}/{key}_60s.mp4"
    print(f"🎥 Rendering 60s MP4: {video_out_path}...")

    # Create concat demuxer file
    concat_txt = f"{work_dir}/concat.txt"
    with open(concat_txt, "w") as f:
        for s in slide_paths:
            f.write(f"file '{s}'\nduration 12\n")
        f.write(f"file '{slide_paths[-1]}'\n")

    vid_cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_txt,
        "-i", mixed_audio_path,
        "-c:v", "libx264", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-t", "60.00",
        "-movflags", "+faststart",
        video_out_path
    ]
    res = subprocess.run(vid_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if res.returncode != 0:
        print("❌ FFmpeg error:", res.stderr.decode()[:400])
        return None

    video_url = f"/videos/saathi_diwali_chhath/{key}_60s.mp4"
    thumb_url = f"/videos/saathi_diwali_chhath/poster_{key}.jpg"

    print(f"✓ Video ready (60.0s): {video_out_path}")

    # 5. Insert/Update in PostgreSQL saathi_db
    with get_db_cursor(commit=True) as cur:
        cur.execute("""
            INSERT INTO saathi_festival_ad_campaigns (
                campaign_key, festival_type, festival_name_hi, festival_name_en,
                target_state, target_district, target_tehsils,
                language_dialect, language_dialect_hi, title_hi, title_en,
                script_text_hi, script_text_en, video_url, thumbnail_url,
                duration_seconds, aspect_ratio, sponsor_name, is_active
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 60.00, '9:16', %s, TRUE
            )
            ON CONFLICT (campaign_key) DO UPDATE SET
                title_hi = EXCLUDED.title_hi,
                title_en = EXCLUDED.title_en,
                script_text_hi = EXCLUDED.script_text_hi,
                script_text_en = EXCLUDED.script_text_en,
                video_url = EXCLUDED.video_url,
                thumbnail_url = EXCLUDED.thumbnail_url,
                target_tehsils = EXCLUDED.target_tehsils,
                duration_seconds = 60.00;
        """, (
            campaign["key"], campaign["festival_type"], campaign["festival_name_hi"], campaign["festival_name_en"],
            "Bihar", campaign["district"], campaign["tehsils"],
            campaign["language"], campaign["language_hi"], campaign["title_hi"], campaign["title_en"],
            campaign["script_hi"], campaign["script_en"], video_url, thumb_url,
            "Saathi CyberScape & Sada Haq"
        ))
    print(f"✓ Database record committed for {key}")
    return video_out_path

def main():
    print("🚀 Starting Saathi Diwali & Chhath Festival Reel Generator...")
    start_time = time.time()
    for camp in CAMPAIGNS:
        generate_video(camp)
    print(f"\n🎉 All {len(CAMPAIGNS)} 60s festival reels generated in {round(time.time() - start_time, 2)}s!")

if __name__ == "__main__":
    main()
