"""
Build a compact, normalized worldwide college directory at database/seed/world_colleges.json
from C:\\Users\\HP\\Desktop\\wrldclst plus global Tier-1 & international institutions.
"""
import json
import os
import re
from pathlib import Path

WRLDCLST_DIR = Path(r"C:\Users\HP\Desktop\wrldclst")
OUTPUT_FILE = Path(__file__).parent / "world_colleges.json"

# Additional major global & Tier-1/2 universities across 35+ countries
GLOBAL_EXPANSION = [
    # India (Tier-1 & National Institutes complementing wrldclst)
    ("Indian Institute of Technology Bombay (IIT Bombay)", "Mumbai", "Maharashtra", "India", "Institute of National Importance", ["IITB", "IIT Bombay"]),
    ("Indian Institute of Technology Delhi (IIT Delhi)", "New Delhi", "Delhi", "India", "Institute of National Importance", ["IITD", "IIT Delhi"]),
    ("Indian Institute of Technology Madras (IIT Madras)", "Chennai", "Tamil Nadu", "India", "Institute of National Importance", ["IITM", "IIT Madras"]),
    ("Indian Institute of Technology Kanpur (IIT Kanpur)", "Kanpur", "Uttar Pradesh", "India", "Institute of National Importance", ["IITK", "IIT Kanpur"]),
    ("Indian Institute of Technology Kharagpur (IIT Kharagpur)", "Kharagpur", "West Bengal", "India", "Institute of National Importance", ["IITKGP"]),
    ("Indian Institute of Technology Roorkee (IIT Roorkee)", "Roorkee", "Uttarakhand", "India", "Institute of National Importance", ["IITR"]),
    ("Indian Institute of Technology Guwahati (IIT Guwahati)", "Guwahati", "Assam", "India", "Institute of National Importance", ["IITG"]),
    ("Indian Institute of Science (IISc Bangalore)", "Bengaluru", "Karnataka", "India", "Research University", ["IISc"]),
    ("BITS Pilani", "Pilani", "Rajasthan", "India", "Deemed University", ["Birla Institute of Technology and Science Pilani"]),
    ("Delhi Technological University (DTU)", "New Delhi", "Delhi", "India", "State University", ["DTU", "DCE"]),
    ("Netaji Subhas University of Technology (NSUT)", "New Delhi", "Delhi", "India", "State University", ["NSUT", "NSIT"]),
    ("National Institute of Technology Trichy (NIT Trichy)", "Tiruchirappalli", "Tamil Nadu", "India", "Institute of National Importance", ["NITT"]),
    ("National Institute of Technology Surathkal (NITK)", "Mangaluru", "Karnataka", "India", "Institute of National Importance", ["NITK"]),
    ("National Institute of Technology Warangal (NITW)", "Warangal", "Telangana", "India", "Institute of National Importance", ["NITW"]),
    ("Vellore Institute of Technology (VIT Vellore)", "Vellore", "Tamil Nadu", "India", "Private University", ["VIT"]),
    ("SRM Institute of Science and Technology", "Chennai", "Tamil Nadu", "India", "Private University", ["SRMIST"]),
    ("Manipal Institute of Technology (MIT Manipal)", "Manipal", "Karnataka", "India", "Private University", ["MIT Manipal"]),
    ("Jadavpur University", "Kolkata", "West Bengal", "India", "State University", ["JU"]),
    ("Anna University", "Chennai", "Tamil Nadu", "India", "State University", ["CEG", "Anna Univ"]),
    ("University of Delhi (North Campus)", "New Delhi", "Delhi", "India", "Central University", ["DU"]),
    # United States
    ("Massachusetts Institute of Technology (MIT)", "Cambridge", "Massachusetts", "United States", "Private University", ["MIT"]),
    ("Stanford University", "Stanford", "California", "United States", "Private University", ["Stanford"]),
    ("Harvard University", "Cambridge", "Massachusetts", "United States", "Private University", ["Harvard"]),
    ("University of California, Berkeley", "Berkeley", "California", "United States", "Public University", ["UC Berkeley", "Cal"]),
    ("Carnegie Mellon University", "Pittsburgh", "Pennsylvania", "United States", "Private University", ["CMU"]),
    ("Georgia Institute of Technology", "Atlanta", "Georgia", "United States", "Public University", ["Georgia Tech"]),
    ("University of Texas at Austin", "Austin", "Texas", "United States", "Public University", ["UT Austin"]),
    # United Kingdom
    ("University of Oxford", "Oxford", "England", "United Kingdom", "Public University", ["Oxford"]),
    ("University of Cambridge", "Cambridge", "England", "United Kingdom", "Public University", ["Cambridge"]),
    ("Imperial College London", "London", "England", "United Kingdom", "Public University", ["Imperial"]),
    ("University College London (UCL)", "London", "England", "United Kingdom", "Public University", ["UCL"]),
    ("University of Edinburgh", "Edinburgh", "Scotland", "United Kingdom", "Public University", ["Edinburgh"]),
    # Canada
    ("University of Toronto", "Toronto", "Ontario", "Canada", "Public University", ["UofT"]),
    ("University of Waterloo", "Waterloo", "Ontario", "Canada", "Public University", ["UWaterloo"]),
    ("University of British Columbia", "Vancouver", "British Columbia", "Canada", "Public University", ["UBC"]),
    ("McGill University", "Montreal", "Quebec", "Canada", "Public University", ["McGill"]),
    # Asia-Pacific & Middle East
    ("National University of Singapore (NUS)", "Singapore", "Central Region", "Singapore", "Public University", ["NUS"]),
    ("Nanyang Technological University (NTU)", "Singapore", "West Region", "Singapore", "Public University", ["NTU"]),
    ("University of Tokyo", "Tokyo", "Tokyo", "Japan", "Public University", ["UTokyo"]),
    ("Kyoto University", "Kyoto", "Kyoto", "Japan", "Public University", ["KyotoU"]),
    ("KAIST", "Daejeon", "Daejeon", "South Korea", "Public University", ["Korea Advanced Institute of Science and Technology"]),
    ("Seoul National University", "Seoul", "Seoul", "South Korea", "Public University", ["SNU"]),
    ("University of Melbourne", "Melbourne", "Victoria", "Australia", "Public University", ["UniMelb"]),
    ("University of Sydney", "Sydney", "New South Wales", "Australia", "Public University", ["USYD"]),
    ("Australian National University", "Canberra", "Australian Capital Territory", "Australia", "Public University", ["ANU"]),
    ("University of Malaya", "Kuala Lumpur", "Kuala Lumpur", "Malaysia", "Public University", ["UM"]),
    ("Universiti Teknologi Malaysia", "Johor Bahru", "Johor", "Malaysia", "Public University", ["UTM"]),
    ("Chulalongkorn University", "Bangkok", "Bangkok", "Thailand", "Public University", ["Chula"]),
    ("Vietnam National University, Hanoi", "Hanoi", "Hanoi", "Vietnam", "Public University", ["VNU Hanoi"]),
    ("National University of Sciences and Technology (NUST)", "Islamabad", "Islamabad Capital Territory", "Pakistan", "Public University", ["NUST"]),
    ("University of Dhaka", "Dhaka", "Dhaka", "Bangladesh", "Public University", ["DU Dhaka"]),
    ("Bangladesh University of Engineering and Technology (BUET)", "Dhaka", "Dhaka", "Bangladesh", "Public University", ["BUET"]),
    ("University of Colombo", "Colombo", "Western", "Sri Lanka", "Public University", ["UOC"]),
    ("Tribhuvan University", "Kathmandu", "Bagmati", "Nepal", "Public University", ["TU Nepal"]),
    ("Khalifa University", "Abu Dhabi", "Abu Dhabi", "United Arab Emirates", "Public University", ["KU"]),
    ("King Fahd University of Petroleum and Minerals", "Dhahran", "Eastern Province", "Saudi Arabia", "Public University", ["KFUPM"]),
    # Europe
    ("ETH Zurich", "Zurich", "Zurich", "Switzerland", "Public University", ["ETHZ"]),
    ("EPFL", "Lausanne", "Vaud", "Switzerland", "Public University", ["Ecole Polytechnique Federale de Lausanne"]),
    ("Technical University of Munich (TUM)", "Munich", "Bavaria", "Germany", "Public University", ["TUM"]),
    ("Sorbonne University", "Paris", "Ile-de-France", "France", "Public University", ["Sorbonne"]),
    ("Politecnico di Milano", "Milan", "Lombardy", "Italy", "Public University", ["Polimi"]),
    ("Polytechnic University of Madrid", "Madrid", "Madrid", "Spain", "Public University", ["UPM"]),
    ("Delft University of Technology (TU Delft)", "Delft", "South Holland", "Netherlands", "Public University", ["TU Delft"]),
    ("KTH Royal Institute of Technology", "Stockholm", "Stockholm", "Sweden", "Public University", ["KTH"]),
    ("Trinity College Dublin", "Dublin", "Leinster", "Ireland", "Public University", ["TCD"]),
    ("University of Warsaw", "Warsaw", "Masovian", "Poland", "Public University", ["UW"]),
    # Africa & Latin America
    ("University of Cape Town", "Cape Town", "Western Cape", "South Africa", "Public University", ["UCT"]),
    ("University of the Witwatersrand", "Johannesburg", "Gauteng", "South Africa", "Public University", ["Wits"]),
    ("University of Nairobi", "Nairobi", "Nairobi", "Kenya", "Public University", ["UoN"]),
    ("Cairo University", "Giza", "Giza", "Egypt", "Public University", ["CU"]),
    ("University of Lagos", "Lagos", "Lagos", "Nigeria", "Public University", ["UNILAG"]),
    ("University of Sao Paulo (USP)", "Sao Paulo", "Sao Paulo", "Brazil", "Public University", ["USP"]),
    ("National Autonomous University of Mexico (UNAM)", "Mexico City", "Mexico City", "Mexico", "Public University", ["UNAM"]),
    ("University of Buenos Aires", "Buenos Aires", "Buenos Aires", "Argentina", "Public University", ["UBA"]),
    ("University of Auckland", "Auckland", "Auckland", "New Zealand", "Public University", ["UoA"]),
]


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def build():
    records = []
    seen = set()

    def add_record(name, city, state, country, inst_type="University/College", aliases=None):
        key = (normalize(name), normalize(state), normalize(country))
        if key in seen or not name.strip():
            return
        seen.add(key)
        records.append({
            "official_name": name.strip(),
            "city": city.strip(),
            "state": state.strip(),
            "country": country.strip(),
            "institution_type": inst_type,
            "aliases": aliases or [],
        })

    # 1. Add Global Expansion institutions first
    for item in GLOBAL_EXPANSION:
        add_record(*item)

    # 2. Import all colleges from C:\Users\HP\Desktop\wrldclst
    if WRLDCLST_DIR.exists():
        for country_dir in sorted(WRLDCLST_DIR.iterdir()):
            if not country_dir.is_dir():
                continue
            country = country_dir.name
            for state_dir in sorted(country_dir.iterdir()):
                if not state_dir.is_dir():
                    continue
                state = state_dir.name
                for city_dir in sorted(state_dir.iterdir()):
                    if not city_dir.is_dir():
                        continue
                    city = city_dir.name
                    for college_dir in sorted(city_dir.iterdir()):
                        if college_dir.is_dir():
                            add_record(college_dir.name, city, state, country)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False)

    countries = sorted({r["country"] for r in records})
    print(f"Built {len(records)} colleges across {len(countries)} countries -> {OUTPUT_FILE}")


if __name__ == "__main__":
    build()
