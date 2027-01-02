# -*- coding: utf-8 -*-

# Library of Congress Classification names, for the call-number shelf on the
# statistics page (Carrel spec 12). Names are shortened from the published LCC
# outline. I, O, W, X and Y are not LCC classes.

CLASSES = {
    "A": "General works",
    "B": "Philosophy, psychology, religion",
    "C": "Auxiliary sciences of history",
    "D": "World history",
    "E": "History of the Americas",
    "F": "Local history of the Americas",
    "G": "Geography, anthropology, recreation",
    "H": "Social sciences",
    "J": "Political science",
    "K": "Law",
    "L": "Education",
    "M": "Music",
    "N": "Fine arts",
    "P": "Language and literature",
    "Q": "Science",
    "R": "Medicine",
    "S": "Agriculture",
    "T": "Technology",
    "U": "Military science",
    "V": "Naval science",
    "Z": "Books and libraries",
}

# The subclasses a general library is likely to hold in quantity. A subclass
# missing here still gets its row, labelled by its letters alone.
SUBCLASSES = {
    "B": "Philosophy",
    "BF": "Psychology",
    "BJ": "Ethics",
    "BL": "Religions, mythology",
    "BQ": "Buddhism",
    "BR": "Christianity",
    "BS": "The Bible",
    "BX": "Christian denominations",
    "CT": "Biography",
    "D": "History, general",
    "DA": "Great Britain",
    "DC": "France",
    "DD": "Germany",
    "DF": "Greece",
    "DG": "Italy",
    "DK": "Russia and eastern Europe",
    "DS": "Asia",
    "E": "United States",
    "F": "Americas, local",
    "GN": "Anthropology",
    "GR": "Folklore",
    "GV": "Recreation and games",
    "HB": "Economic theory",
    "HC": "Economic history",
    "HD": "Industry and labour",
    "HF": "Commerce",
    "HG": "Finance",
    "HM": "Sociology",
    "HN": "Social history",
    "HQ": "Family, gender, sexuality",
    "HV": "Social pathology, crime",
    "JC": "Political theory",
    "ML": "Literature on music",
    "N": "Visual arts",
    "NC": "Drawing and design",
    "ND": "Painting",
    "P": "Linguistics",
    "PA": "Greek and Latin",
    "PE": "English language",
    "PG": "Slavic literature",
    "PL": "East Asian literature",
    "PN": "Literature, general",
    "PQ": "Romance literatures",
    "PR": "English literature",
    "PS": "American literature",
    "PT": "Germanic literatures",
    "PZ": "Fiction and juvenile",
    "Q": "Science, general",
    "QA": "Mathematics and computing",
    "QB": "Astronomy",
    "QC": "Physics",
    "QD": "Chemistry",
    "QE": "Geology",
    "QH": "Natural history, biology",
    "QL": "Zoology",
    "QP": "Physiology",
    "RA": "Public health",
    "RC": "Internal medicine",
    "T": "Technology, general",
    "TA": "Engineering",
    "TK": "Electrical engineering",
    "TR": "Photography",
    "TS": "Manufactures",
    "TT": "Handicrafts",
    "TX": "Cooking and home economics",
    "U": "Military science, general",
    "Z": "Books, writing, libraries",
}


def split(call_number):
    """("P", "PS") for "PS3612 .E3353", or None when it is not LCC."""
    letters = ""
    for char in (call_number or "").strip().upper():
        if not ("A" <= char <= "Z") or len(letters) == 3:
            break
        letters += char
    if not letters or letters[0] not in CLASSES:
        return None
    return letters[0], letters
