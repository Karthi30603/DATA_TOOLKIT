"""CT thorax STANDARD pathology list: merge synonym / free-text names into one standard label, drop normal
measurements, park abdomen-pelvis and very rare findings in OTHER. Rules are ordered: first match wins.
Writes ct_thorax_standard_list.csv, ct_thorax_name_to_standard.csv, ct_thorax_pick200_standard_counts.csv"""
import csv, re, collections
D = '/raid/karthika/GEN_ANNO/results/ct_thorax_pathologies/'
DROP = r'\b(size|span|length|calibre|caliber|dimension|diameter|measurement|volume|normal|uterus|kidney length|prostate size|appendix)\b'
RULES = [  # (group, standard, regex) - order matters
 ('Devices', 'Tubes / lines / devices', r'\btube\b|catheter|\bline\b|pacemaker|chemoport|\bport\b|intercostal drain|\bdrain\b|stent|sutures?\b|\bclips?\b|staples|foreign body|prosthe|sternotomy|cardiac device|valve replacement'),
 ('Chest wall / bones', 'Subcutaneous / surgical emphysema', r'subcutaneous (emphysema|air)|surgical emphysema'),
 ('Chest wall / bones', 'Subcutaneous oedema / anasarca', r'subcutaneous (oedema|edema)|anasarca|soft tissue (oedema|edema)'),
 ('Upper abdomen', 'Calcified liver / spleen granuloma', r'(hepatic|splenic|liver|spleen).*(granulom|calcif)|(granulom|calcif).*(hepatic|splenic|liver|spleen)'),
 ('Mediastinum / heart', 'Calcified mediastinal / hilar nodes', r'calcified (mediastinal|hilar|subcarinal|paratracheal|lymph)|calcified.*nodes'),
 ('Lung', 'Calcified pulmonary nodule / granuloma', r'calcified (pulmonary |lung |parenchymal )?(nodule|granulom|focus|foci)|pulmonary granulom|calcified granulom|granulom'),
 ('Chest wall / bones', 'Thyroid nodule / goitre', r'thyroid|goit'),
 ('Chest wall / bones', 'Breast mass / nodule', r'breast.*(mass|nodul|lesion|cyst)|breast$'),
 ('Upper abdomen', 'Liver lesion (cyst / metastasis / mass)', r'(hepatic|liver).*(cyst|lesion|metasta|mass|haemangioma|hemangioma|abscess|hypodens|sol\b)|(cyst|lesion|metasta|mass).*(hepatic|liver)'),
 ('Upper abdomen', 'Renal cyst', r'renal cyst|kidney cyst|cortical cyst|bosniak|parapelvic cyst'),
 ('Upper abdomen', 'Renal calculus', r'renal calc|nephrolith|kidney (stone|calc)|^calculus$|renal stone'),
 ('Upper abdomen', 'Fatty liver', r'steatosis|fatty liver|fatty infiltration of (the )?liver|hepatic fat|^fatty infiltration$'),
 ('Upper abdomen', 'Hepatomegaly', r'hepatomegal|hepatosplenomegal'),
 ('Upper abdomen', 'Splenomegaly', r'splenomegal'),
 ('Upper abdomen', 'Gallstones', r'gallstone|cholelith|gall ?bladder calcul'),
 ('Upper abdomen', 'Ascites / free fluid', r'ascites|free fluid|peritoneal fluid'),
 ('Mediastinum / heart', 'Mediastinal / hilar lymph nodes', r'^nodal metastases$'),
 ('Lung', 'Lung / mediastinal mass', r'(lung|pulmonary|pleural|mediastin|hilar|thymi|bronch|lob[ea]|apical|retrocrural|paratracheal).*(mass|neoplas|malignan|carcinoma|tumou?r|lesion)|(mass|neoplas|malignan|carcinoma|tumou?r).*(lung|pulmonary|pleural|mediastin|hilar|lob[ea])|thymic (mass|lesion|tumou?r)|bronchogenic|^mass$'),
 ('Lung', 'Lung / pleural metastases', r'metasta'),
 ('Pleura', 'Pneumothorax', r'pneumothora'),
 ('Pleura', 'Empyema / loculated collection', r'empyema|loculated|pleural collection'),
 ('Pleura', 'Pleural effusion', r'pleural effusion|hydrothorax|haemothorax|hemothorax|^effusion$|pleural fluid'),
 ('Pleura', 'Pleural thickening / plaque', r'pleural (thicken|plaque|calcif)|fibrothorax'),
 ('Mediastinum / heart', 'Pneumomediastinum', r'pneumomediast'),
 ('Mediastinum / heart', 'Pericardial effusion', r'pericardial'),
 ('Mediastinum / heart', 'Coronary artery calcification', r'coronary'),
 ('Mediastinum / heart', 'Aortic calcification / atherosclerosis', r'aort.*(calcif|atheros)|atheroscl|atheromatous|arch calcif|vascular calcif'),
 ('Mediastinum / heart', 'Cardiomegaly', r'cardiomegal|cardiac (enlarg|silhouette)|(atrial|ventricular) enlarg|chamber enlarg'),
 ('Lung', 'Pulmonary artery enlargement / PAH', r'pulmonary (arter|hypert|trunk)|pulmonary artery'),
 ('Mediastinum / heart', 'Axillary lymph nodes', r'axill'),
 ('Mediastinum / heart', 'Mediastinal / hilar lymph nodes', r'(mediastin|hilar|subcarinal|paratracheal|prevascular|aortopulmonary).*(node|lymph)|^lymph ?nodes?$|lymphadenopath|^nodal metastases$|tuberculous lymph'),
 ('Lung', 'Pulmonary tuberculosis', r'tubercul|koch|\btb\b'),
 ('Lung', 'Cavity / lung abscess', r'cavit|abscess'),
 ('Lung', 'Bullae / lung cysts', r'bulla|bleb|pneumatocele|(pulmonary|lung|subpleural|parenchymal) cyst|cystic (lucen|change)'),
 ('Lung', 'Emphysema', r'emphysem'),
 ('Lung', 'Bronchiectasis', r'bronchiecta'),
 ('Lung', 'Bronchial wall thickening / mucus plugging', r'bronchial wall|peribronch|mucus|mucoid|airway (impaction|thicken)|bronchitis'),
 ('Lung', 'Centrilobular nodules / tree-in-bud', r'centrilobular|tree.?in.?bud'),
 ('Lung', 'Mosaic attenuation / air trapping', r'mosaic|air.?trapping|hyperinfla'),
 ('Lung', 'Interlobular septal / interstitial thickening', r'septal|crazy|interstitial'),
 ('Lung', 'Ground-glass opacity', r'ground.?glass|\bggo'),
 ('Lung', 'Pulmonary fibrosis / fibrotic bands', r'fibro(sis|tic|calcific|nodular|us band|atelect)|reticul|honeycomb|parenchymal band|scarring'),
 ('Lung', 'Consolidation / pneumonia', r'consolidat|pneumoni|infective|infection|air.?space|patchy opacit'),
 ('Lung', 'Lobar collapse', r'collapse'),
 ('Lung', 'Atelectasis (subsegmental / compressive / dependent)', r'atelecta|volume loss|dependent (densit|change|opacit)|subpleural (densit|opacit)'),
 ('Lung', 'Pulmonary nodule', r'nodul'),
 ('Chest wall / bones', 'Rib fracture', r'rib.*fract|fract.*rib'),
 ('Chest wall / bones', 'Vertebral fracture', r'vertebr.*fract|compression fract|wedge|burst fract|collapse of vertebra'),
 ('Chest wall / bones', 'Other fracture (sternum / clavicle / scapula)', r'fract'),
 ('Chest wall / bones', 'Bone lesion (lytic / sclerotic / haemangioma)', r'lytic|sclerotic|blastic|bone lesion|bony lesion|haemangioma|hemangioma|enostos|bone island'),
 ('Chest wall / bones', 'Osteopenia / osteoporosis', r'osteopen|osteopor'),
 ('Chest wall / bones', 'Scoliosis / kyphosis', r'scolio|kyphos'),
 ('Chest wall / bones', 'Spondylosis / degenerative spine', r'spondylo(sis|tic)|osteophyt|degenerat|\bdisc\b|modic|endplate|opll|ligament ossif|schmorl|dish\b'),
 ('Chest wall / bones', 'Diaphragmatic eventration / hernia', r'eventration|diaphragm|hiat'),
 ('Chest wall / bones', 'Oesophageal thickening / dilatation', r'oesophag|esophag'),
]
RULES = [(g, s, re.compile(p, re.I)) for g, s, p in RULES]
def standard(name):
    n = (name or '').strip()
    if not n: return None
    if re.search(DROP, n, re.I): return ('DROP', 'normal / measurement')
    for g, s, p in RULES:
        if p.search(n): return (g, s)
    return ('OTHER', 'Other (abdomen-pelvis / rare)')
def load(path, col):
    out = {}
    for r in csv.DictReader(open(path)):
        out[r['study_id']] = [p.strip() for p in r[col].split(';') if p.strip()]
    return out
dec1 = load(D + 'ct_thorax_2026-12-01_cases.csv', 'pathologies')        # unbiased daily sample (prevalence)
pick = load(D + 'ct_thorax_pick200_cases.csv', 'pathologies')
names = collections.Counter(n for d in (dec1, pick) for v in d.values() for n in v)
with open(D + 'ct_thorax_name_to_standard.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['raw_name', 'n_mentions', 'group', 'standard'])
    for n, k in names.most_common(): w.writerow([n, k, *standard(n)])
def count(d):
    c = collections.Counter()
    for v in d.values():
        for s in {standard(n) for n in v}:
            if s and s[0] not in ('DROP',): c[s] += 1
    return c
c1, c2 = count(dec1), count(pick)
order = ['Lung', 'Pleura', 'Mediastinum / heart', 'Chest wall / bones', 'Upper abdomen', 'Devices', 'OTHER']
stds = sorted({s for s in list(c1) + list(c2)}, key=lambda s: (order.index(s[0]), -c1[s]))
with open(D + 'ct_thorax_standard_list.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['group', 'standard_pathology', 'dec01_studies_of_%d' % len(dec1), 'dec01_pct', 'pick200_studies'])
    for s in stds: w.writerow([s[0], s[1], c1[s], round(100 * c1[s] / len(dec1), 1), c2[s]])
with open(D + 'ct_thorax_pick200_standard_counts.csv', 'w', newline='') as fh:
    w = csv.writer(fh); w.writerow(['study_id', 'standard_pathologies'])
    for sid, v in pick.items(): w.writerow([sid, '; '.join(sorted({standard(n)[1] for n in v if standard(n) and standard(n)[0] not in ('DROP', 'OTHER')}))])
for s in stds: print(f"{s[0]:20s} {c1[s]:4d} {100*c1[s]/len(dec1):5.1f}%  {c2[s]:4d}  {s[1]}")
oth = collections.Counter(n for n in names.elements() if standard(n)[0] == 'OTHER')
print('--- top OTHER names:', oth.most_common(40))
