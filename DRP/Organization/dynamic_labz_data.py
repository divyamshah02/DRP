"""Who and what Dynamic Labz is: the people, vendors, customers, items and recipes behind the demo company.

Dynamic Labz makes laboratory instruments and equipment in Ahmedabad: pH meters, magnetic stirrers,
benchtop centrifuges, water baths, incubators and stainless-steel lab benches. Everything is fictional."""
from decimal import Decimal as D

COMPANY = {
    'name': 'Dynamic Labz', 'slug': 'dynamiclabz', 'legal_name': 'Dynamic Labz Private Limited',
    'email': 'info@dynamiclabz.net', 'phone': '+91 90544 13199', 'website': 'https://www.dynamiclabz.net',
    'address': '603, Siddhi Sadhan Apartment, Paldi', 'city': 'Ahmedabad', 'state': 'Gujarat', 'country': 'India', 'postal_code': '380007',
    'tax_id': '24AAKCD4821M1ZT',
    'footer': 'Bank: Axis Bank, Paldi branch · A/C 9170 2004 5521 · IFSC UTIB0000142 · Payment within the agreed credit days. '
              'Goods once sold are not returnable without prior approval. Subject to Ahmedabad jurisdiction.',
}

BRANCHES = [('NRD', 'Naroda Plant', 'Plot 214, GIDC Naroda Phase II', 'Ahmedabad')]
DEPARTMENTS = [('MGT', 'Management'), ('PRO', 'Procurement'), ('STO', 'Stores'), ('PRD', 'Production'), ('QLT', 'Quality'),
               ('SAL', 'Sales & Marketing'), ('FIN', 'Finance'), ('HRA', 'HR & Administration')]
WAREHOUSES = [('RM', 'Raw Material Store', 'NRD'), ('FG', 'Finished Goods Store', 'NRD'), ('SPR', 'Spares & Consumables', 'NRD')]
TAX_RATES = [('GST 18%', 18), ('GST 12%', 12), ('GST 5%', 5), ('GST 28%', 28), ('Exempt', 0)]

# (code, name, designation, department, monthly basic, hired, app role (standard role name) or None)
PEOPLE = [
    ('Rahul', 'Mehta', 'Managing Director', 'MGT', 85000, (2019, 6, 3), 'Administrator'),
    ('Hetal', 'Shah', 'Purchase Manager', 'PRO', 42000, (2021, 2, 15), 'Buyer'),
    ('Imran', 'Qureshi', 'Stores In-charge', 'STO', 24000, (2021, 8, 2), 'Store keeper'),
    ('Vikram', 'Patel', 'Production Manager', 'PRD', 55000, (2020, 1, 20), 'Production manager'),
    ('Jignesh', 'Solanki', 'Production Supervisor', 'PRD', 28000, (2022, 4, 11), 'Production supervisor'),
    ('Dinesh', 'Chauhan', 'Assembly Technician', 'PRD', 16000, (2022, 9, 5), None),
    ('Ramesh', 'Vaghela', 'Assembly Technician', 'PRD', 15500, (2023, 1, 16), None),
    ('Sunita', 'Parmar', 'Calibration Technician', 'QLT', 20000, (2023, 6, 1), None),
    ('Aditi', 'Bhatt', 'Quality Engineer', 'QLT', 34000, (2022, 11, 7), 'Team member'),
    ('Nisha', 'Desai', 'Sales Manager', 'SAL', 50000, (2020, 7, 6), 'Sales manager'),
    ('Karan', 'Joshi', 'Sales Executive', 'SAL', 24000, (2024, 3, 4), 'Sales executive'),
    ('Priyanka', 'Rathod', 'Sales Executive', 'SAL', 22000, (2025, 2, 17), 'Sales executive'),
    ('Mehul', 'Parikh', 'Finance Manager', 'FIN', 48000, (2020, 10, 12), 'Finance manager'),
    ('Kavita', 'Nair', 'Accounts Executive', 'FIN', 22000, (2024, 8, 19), 'Accountant'),
    ('Pooja', 'Trivedi', 'HR Manager', 'HRA', 36000, (2021, 5, 24), 'HR manager'),
    ('Arjun', 'Thakkar', 'Machine Operator', 'PRD', 15000, (2026, 7, 6), None),     # joined during the period
    ('Ritu', 'Sharma', 'Dispatch Executive', 'STO', 17000, (2026, 9, 14), None),    # joined during the period
]

CATEGORIES = ['Metals', 'Electronics', 'Motors & Heating', 'Plastics & Enclosures', 'Packaging', 'Consumables', 'Instruments', 'Equipment', 'Lab Furniture']

# sku: (name, category, unit, buying price, reorder level, vendor key)
RAW = {
    'SS-304-12': ('Stainless steel 304 sheet 1.2 mm', 'Metals', 'kg', 265, 320, 'steel'),
    'MS-ANG-40': ('Mild steel angle 40x40', 'Metals', 'kg', 68, 150, 'steel'),
    'PCB-PH': ('pH meter PCB assembly', 'Electronics', 'pcs', 640, 45, 'electro'),
    'PCB-CTL': ('Controller PCB (stirrer, bath, incubator)', 'Electronics', 'pcs', 520, 90, 'electro'),
    'MCU-ARM': ('ARM Cortex microcontroller', 'Electronics', 'pcs', 210, 120, 'electro'),
    'LCD-43': ('LCD display 4.3 inch', 'Electronics', 'pcs', 480, 80, 'display'),
    'PRB-PH': ('pH electrode, glass body', 'Electronics', 'pcs', 850, 45, 'sensor'),
    'PT100': ('PT100 temperature sensor', 'Electronics', 'pcs', 180, 120, 'sensor'),
    'SMPS-12': ('12 V SMPS power supply', 'Electronics', 'pcs', 290, 120, 'electro'),
    'WIRE-SET': ('Wiring harness set', 'Electronics', 'set', 140, 120, 'cable'),
    'MOT-DC24': ('DC motor 24 V', 'Motors & Heating', 'pcs', 720, 60, 'motor'),
    'MOT-BLDC': ('BLDC motor 10,000 rpm', 'Motors & Heating', 'pcs', 4200, 12, 'motor'),
    'HTR-500': ('Ceramic heating plate 500 W', 'Motors & Heating', 'pcs', 950, 50, 'heater'),
    'HTR-1500': ('Immersion heating element 1500 W', 'Motors & Heating', 'pcs', 820, 30, 'heater'),
    'ENC-ABS': ('ABS instrument enclosure', 'Plastics & Enclosures', 'pcs', 360, 100, 'plastics'),
    'ROT-AL6': ('Aluminium rotor, 6 x 15 ml', 'Plastics & Enclosures', 'pcs', 1150, 14, 'plastics'),
    'KNOB-SET': ('Control knob set', 'Plastics & Enclosures', 'set', 45, 200, 'plastics'),
    'FST-KIT': ('Stainless fastener kit', 'Consumables', 'pack', 95, 200, 'fasteners'),
    'INS-GW': ('Glass wool insulation', 'Consumables', 'kg', 210, 40, 'insul'),
    'PNT-PWD': ('Powder coating, RAL 9003', 'Consumables', 'kg', 380, 25, 'paint'),
    'SLD-WIRE': ('Solder wire, lead free', 'Consumables', 'kg', 1450, 3, 'cable'),
    'BOX-S': ('Carton box, small', 'Packaging', 'pcs', 38, 150, 'pack'),
    'BOX-M': ('Carton box, medium', 'Packaging', 'pcs', 62, 120, 'pack'),
    'BOX-L': ('Carton box, large', 'Packaging', 'pcs', 140, 60, 'pack'),
    'FOAM-SET': ('Foam packaging set', 'Packaging', 'set', 55, 200, 'pack'),
}

# sku: (name, category, selling price, reorder level, monthly units at full volume)
FINISHED = {
    'DL-PH100': ('DL-pH100 Digital pH Meter', 'Instruments', 7800, 20, 82),
    'DL-MS200': ('DL-MS200 Magnetic Stirrer with Hot Plate', 'Instruments', 9900, 20, 71),
    'DL-CF300': ('DL-CF300 Benchtop Centrifuge, 6 x 15 ml', 'Equipment', 21500, 8, 27),
    'DL-WB400': ('DL-WB400 Digital Water Bath, 12 L', 'Equipment', 12800, 10, 35),
    'DL-IN500': ('DL-IN500 Laboratory Incubator, 50 L', 'Equipment', 28500, 5, 18),
    'DL-BN600': ('DL-BN600 Stainless Lab Workbench, 1.5 m', 'Lab Furniture', 19800, 4, 15),
}

# finished sku: [(raw sku, quantity per unit)]
RECIPES = {
    'DL-PH100': [('PCB-PH', 1), ('MCU-ARM', 1), ('LCD-43', 1), ('PRB-PH', 1), ('PT100', 1), ('SMPS-12', 1), ('ENC-ABS', 1), ('WIRE-SET', 1), ('KNOB-SET', 1),
                 ('FST-KIT', 1), ('SLD-WIRE', D('0.02')), ('BOX-S', 1), ('FOAM-SET', 1)],
    'DL-MS200': [('SS-304-12', D('1.5')), ('PCB-CTL', 1), ('MCU-ARM', 1), ('MOT-DC24', 1), ('HTR-500', 1), ('PT100', 1), ('SMPS-12', 1), ('ENC-ABS', 1),
                 ('KNOB-SET', 2), ('WIRE-SET', 1), ('FST-KIT', 1), ('SLD-WIRE', D('0.02')), ('BOX-M', 1), ('FOAM-SET', 1)],
    'DL-CF300': [('MOT-BLDC', 1), ('ROT-AL6', 1), ('PCB-CTL', 1), ('MCU-ARM', 1), ('LCD-43', 1), ('SMPS-12', 1), ('SS-304-12', 4), ('ENC-ABS', 1),
                 ('WIRE-SET', 1), ('FST-KIT', 1), ('PNT-PWD', D('0.3')), ('SLD-WIRE', D('0.03')), ('BOX-L', 1), ('FOAM-SET', 1)],
    'DL-WB400': [('SS-304-12', 6), ('HTR-1500', 1), ('PCB-CTL', 1), ('MCU-ARM', 1), ('LCD-43', 1), ('PT100', 1), ('INS-GW', D('1.5')), ('SMPS-12', 1),
                 ('WIRE-SET', 1), ('FST-KIT', 1), ('SLD-WIRE', D('0.02')), ('BOX-L', 1), ('FOAM-SET', 1)],
    'DL-IN500': [('SS-304-12', 14), ('MS-ANG-40', 6), ('HTR-1500', 1), ('MOT-DC24', 1), ('PCB-CTL', 1), ('MCU-ARM', 1), ('LCD-43', 1), ('PT100', 2),
                 ('INS-GW', 4), ('SMPS-12', 1), ('WIRE-SET', 1), ('FST-KIT', 2), ('PNT-PWD', D('0.5')), ('SLD-WIRE', D('0.03')), ('BOX-L', 2), ('FOAM-SET', 2)],
    'DL-BN600': [('SS-304-12', 22), ('MS-ANG-40', 18), ('FST-KIT', 3), ('PNT-PWD', 1), ('BOX-L', 1), ('FOAM-SET', 2)],
}

# key: (name, city, GSTIN, credit days, email domain, contact, designation)
VENDORS = {
    'steel': ('Shree Ganesh Steel Traders', 'Ahmedabad', '24AABFS3921K1ZB', 30, 'ganeshsteel.in', 'Bharat Soni', 'Sales head'),
    'electro': ('Alpha Electro Components', 'Bengaluru', '29AAECA5512P1Z8', 45, 'alphaelectro.in', 'Srinivas Rao', 'Key accounts'),
    'motor': ('Precision Motors & Drives Pvt Ltd', 'Coimbatore', '33AAFCP7740L1ZQ', 30, 'precisionmotors.in', 'Lakshmi Iyer', 'Sales manager'),
    'plastics': ('Rajdhani Plastics', 'Vapi', '24AAHFR2208D1ZR', 30, 'rajdhaniplastics.in', 'Hardik Naik', 'Owner'),
    'heater': ('Thermotech Heating Elements', 'Mumbai', '27AAGCT6035B1ZX', 30, 'thermotech.co.in', 'Sandeep Kulkarni', 'Sales engineer'),
    'pack': ('Orbit Packaging Industries', 'Ahmedabad', '24AAJFO8836H1Z3', 15, 'orbitpack.in', 'Mitesh Panchal', 'Director'),
    'fasteners': ('Bharat Fasteners & Hardware', 'Rajkot', '24AACFB4417J1ZM', 15, 'bharatfasteners.in', 'Jayesh Kotak', 'Partner'),
    'display': ('Surya Display Technologies', 'Chennai', '33AAICS9120M1ZL', 45, 'suryadisplay.in', 'Anand Krishnan', 'Account manager'),
    'sensor': ('Aqua-Sense Sensors & Electrodes', 'Hyderabad', '36AAKCA1678N1ZC', 45, 'aquasense.in', 'Neha Reddy', 'Sales manager'),
    'cable': ('Kiran Wire & Cable Co', 'Vadodara', '24AAFFK3350Q1ZS', 30, 'kirancables.in', 'Rajan Mistry', 'Proprietor'),
    'paint': ('Colorcoat Powder Coatings', 'Ahmedabad', '24AAGCC7762R1ZE', 30, 'colorcoat.in', 'Falguni Dave', 'Sales coordinator'),
    'insul': ('Insulwool Industries', 'Pune', '27AAHFI4408C1ZU', 30, 'insulwool.in', 'Prashant Joshi', 'Branch manager'),
}

# (name, city, state, GSTIN, credit days, weight, discount %, contact, designation)
CUSTOMERS = [
    ('Navkar Pharma Labs Pvt Ltd', 'Ahmedabad', 'Gujarat', '24AAGCN5120F1ZP', 45, 9, 4, 'Dr. Mitali Shah', 'Head of QC'),
    ('Aarav Biotech Research', 'Pune', 'Maharashtra', '27AAFCA3871E1ZK', 30, 6, 3, 'Sameer Kulkarni', 'Lab manager'),
    ('Gujarat Institute of Applied Sciences', 'Gandhinagar', 'Gujarat', '24AAATG2204C1ZV', 30, 5, 5, 'Prof. Hiral Desai', 'Purchase officer'),
    ('Meridian Diagnostics Pvt Ltd', 'Mumbai', 'Maharashtra', '27AABCM6619G1ZA', 45, 6, 3, 'Anita D\'Souza', 'Procurement lead'),
    ('Kalpataru Research Institute', 'Hyderabad', 'Telangana', '36AAATK8122L1ZN', 30, 4, 5, 'Dr. Venkat Reddy', 'Principal scientist'),
    ('Zenith Analytical Services', 'Bengaluru', 'Karnataka', '29AABCZ4408H1ZW', 30, 5, 2, 'Pradeep Hegde', 'Operations head'),
    ('Sanjivani Healthcare Labs', 'Surat', 'Gujarat', '24AAHCS7731D1ZG', 15, 4, 0, 'Dr. Ketan Modi', 'Director'),
    ('Orion Agro Sciences', 'Indore', 'Madhya Pradesh', '23AAECO5520K1ZD', 30, 3, 3, 'Rakhi Verma', 'Purchase manager'),
    ('Bharat Water Testing Labs', 'Vadodara', 'Gujarat', '24AAGFB2287M1ZJ', 15, 3, 0, 'Sunil Trivedi', 'Proprietor'),
    ('Tulsi Ayurveda Research Centre', 'Jaipur', 'Rajasthan', '08AAATT6190B1ZH', 30, 2, 4, 'Dr. Meera Sharma', 'Research head'),
    ('Coastal Marine Research Foundation', 'Kochi', 'Kerala', '32AAATC3304P1Z5', 45, 2, 5, 'Dr. Thomas Mathew', 'Registrar'),
    ('Pinnacle Polymers R&D', 'Chennai', 'Tamil Nadu', '33AABCP9015R1ZT', 30, 3, 2, 'Arvind Subramanian', 'R&D manager'),
    ('Anand Dairy Quality Labs', 'Anand', 'Gujarat', '24AAFCA1176T1ZY', 15, 3, 0, 'Bhavin Patel', 'QA head'),
    ('Unity College of Pharmacy', 'Ahmedabad', 'Gujarat', '24AAATU4402E1ZF', 30, 3, 6, 'Dr. Rupal Joshi', 'Dean'),
    ('Skyline Food Analytics', 'Gurugram', 'Haryana', '06AACCS8830N1ZB', 30, 3, 2, 'Nitin Arora', 'Lab director'),
    ('Greenleaf Environmental Labs', 'Nagpur', 'Maharashtra', '27AAHCG2951Q1ZX', 30, 2, 3, 'Swati Deshmukh', 'Technical head'),
    ('Rasayan Chemicals Pvt Ltd', 'Ankleshwar', 'Gujarat', '24AABCR7706J1ZU', 45, 4, 3, 'Alpesh Gandhi', 'Plant chemist'),
    ('Medico Supplies Distributors', 'Rajkot', 'Gujarat', '24AAHFM5584C1ZM', 15, 8, 10, 'Chirag Vyas', 'Partner'),
    ('LabMart India', 'Mumbai', 'Maharashtra', '27AAICL1042D1ZE', 30, 9, 11, 'Rohit Malhotra', 'Category head'),
    ('Ahmedabad Science Equipments Co', 'Ahmedabad', 'Gujarat', '24AAFFA8897B1ZZ', 30, 6, 9, 'Manish Prajapati', 'Owner'),
]

# vendor invoice cost items billed every month: (supplier, description, account code, base amount, GST %, bill day, credit days)
RECURRING = [
    ('Shree Ambica Estates', 'Plant and office rent', '6200', 88000, 18, 1, 7),
    ('Torrent Power Ltd', 'Electricity charges, Naroda plant', '6200', 72000, 0, 8, 14),
    ('Airtel Business', 'Leased line, broadband and mobile plans', '6000', 7800, 18, 5, 10),
    ('Office Mart Stationers', 'Stationery and printer consumables', '6300', 10500, 18, 12, 15),
    ('AdBridge Digital Marketing', 'Digital marketing retainer', '6000', 32000, 18, 6, 15),
    ('Clean & Care Housekeeping', 'Housekeeping and pantry services', '6000', 18500, 18, 3, 10),
]
QUARTERLY = [
    ('Sure Secure Insurance Brokers', 'Property and stock insurance premium', '6000', 54000, 18),
    ('Shah & Associates, Chartered Accountants', 'Accounting, GST filing and audit support', '6000', 30000, 18),
]
