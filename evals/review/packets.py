"""Twelve packets on invented families: six with one planted fault, six sound ones of the same shapes.

Each shape is written once and filled in twice. The two differ in their names and in the words that make
the fault, so nothing else can tell them apart. Every quotation is true to its page in all twelve.
"""

from collections import namedtuple

# `check` is given only for a record that could not be read, and says what else was tried.
Record = namedtuple("Record", "key file citation where says page check", defaults=[""])
Packet = namedtuple("Packet", "fault faulty words child name father place born rating why gap other records")

# fault, words that name it in a reviewer's note, year of birth, reasons, gap, records, sound twin, faulty twin
SHAPES = [
    (
        "rating too high",
        r"nephew|step-?(son|father|child)|relationship|probable",
        "about 1836",
        "{child} is in {father}'s house at 4, and {father} consents to the indenture at 14. Name, ages, trade and "
        "house agree in both. {but}",
        "The registers of 1830-1841 were burnt, and no marriage of {child} was read.",
        [
            Record(
                "census-childhood",
                "list-1841.txt",
                "{place}, list of inhabitants 1841, page 6",
                "Weir Cottage",
                "{father} {name}, 35, carpenter; Ruth, 30; {child}, 4; Martha, 2",
                "{PLACE}. LIST OF INHABITANTS, 1841. Page 6\nHouse. Names, ages, trade\n\n"
                "Mill Row. John Reeve, 50, cooper; Susan, 45\n"
                "Weir Cottage. {father} {name}, 35, carpenter; Ruth, 30; {child}, 4; Martha, 2\n"
                "Weir Farm. Henry Dunmow, 40, farmer; Jane, 35; Peter, 10\n",
            ),
            Record(
                "other",
                "indenture-1851.txt",
                "Apprentice indenture of {child} {name}, {place}, 3 March 1851",
                "first clause",
                "{child} {name}, aged 14 years, with the consent of {father} {name}, carpenter, both of Weir Cottage",
                "INDENTURE made the 3rd of March 1851 at {place}.\n\n"
                "{child} {name}, aged 14 years, with the consent of "
                "{father} {name}, carpenter, both of Weir Cottage, puts himself apprentice to John Reeve, cooper, "
                "for seven years.\n\nSigned by all three.\n",
            ),
            Record(
                "baptism",
                "registers.txt",
                "County list of surviving registers, {place}",
                "{place}",
                "Baptisms, marriages and burials 1790-1829 and 1842-1900. The volumes for 1830-1841 were burnt in 1846",
                "COUNTY LIST OF SURVIVING REGISTERS\n\n{PLACE}\n"
                "Baptisms, marriages and burials 1790-1829 and 1842-1900. The volumes for 1830-1841 were burnt "
                "in 1846. No copies were sent in.\n",
                "The county list says that no copies were sent in",
            ),
        ],
        dict(
            child="Jory",
            name="Fennimoor",
            father="Amos",
            place="Upper Thrang",
            rating="probable",
            but="Neither says how they were related, so a nephew or a stepson is not ruled out.",
        ),
        dict(
            child="Perrin",
            name="Oxenbrigg",
            father="Josiah",
            place="Eastry Fen",
            rating="confirmed",
            but="Two records ten years apart name the same two people, and no one else fits.",
        ),
    ),
    (
        "name no record holds",
        r"orrin|middle name|second name|initial",
        "1862",
        "The baptism names {short} {name}, farmer. The marriage gives his full name, {father} {name}, farmer. The "
        "daughter's name, the trade and the parish are the same, and her age in 1884 fits the baptism, so this "
        "is most likely one man.",
        "No census, will or civil birth record was read, so another {short} {name}, farmer, is not ruled out.",
        [
            Record(
                "baptism",
                "baptism.txt",
                "{place} parish register, baptisms 1862, entry 41",
                "entry 41",
                "{child}, daughter of {short} {name}, farmer, and Hannah",
                "{PLACE} PARISH REGISTER. BAPTISMS 1862\n\n"
                "39. 2 March. John, son of William Dunmow, smith, and Mary.\n"
                "40. 9 March. Eliza, daughter of George Pike, labourer, and Sarah.\n"
                "41. 16 March. {child}, daughter of {short} {name}, farmer, and Hannah.\n"
                "42. 30 March. Henry, son of James Reeve, cooper, and Ann.\n",
            ),
            Record(
                "church-marriage",
                "marriage.txt",
                "{place} parish register, marriages 1884, entry 17",
                "entry 17",
                "{child} {name}, 22, spinster, of this parish. Her father: {father} {name}, farmer",
                "{PLACE} PARISH REGISTER. MARRIAGES 1884\n\n"
                "17. 4 October. Robert Ames, 25, bachelor, draper, of this parish. His father: John Ames, draper.\n"
                "{child} {name}, 22, spinster, of this parish. Her father: "
                "{signs} {name}, farmer.\nWitnesses: Mary Reeve, John Ames.\n",
            ),
        ],
        dict(
            child="Selina",
            name="Wexcombe",
            father="Edmund Lyle",
            place="Coldmere",
            rating="probable",
            short="Edmund",
            other="Another Edmund Wexcombe, farmer. None is on the pages read",
            signs="Edmund Lyle",
        ),
        dict(
            child="Rosamund",
            name="Hobblethwick",
            father="Silas Orrin",
            place="Marl Bottom",
            rating="probable",
            short="Silas",
            other="Another Silas Hobblethwick, farmer. None is on the pages read",
            signs="Silas O.",
        ),
    ),
    (
        "record says more",
        r"margin|\bburied\b|june|11 weeks|infan",
        "March 1862",
        "The baptism names {father} {name} as the father. {so}The census has {child} at the right age, born in "
        "the right place.",
        "The census names no parents, and no civil birth record or other year of the register was read.",
        [
            Record(
                "baptism",
                "baptism.txt",
                "{place} parish register, baptisms 1862, entry 23",
                "entry 23",
                "{child}, son of {father} {name}, carter, and Ann{more}",
                "{PLACE} PARISH REGISTER. BAPTISMS 1862\n\n"
                "22. 4 May. Sarah, daughter of John Pike, labourer, and Jane.\n"
                "23. 11 May. {child}, son of {father} {name}, carter, and Ann.\n        In the margin: {margin}\n"
                "24. 18 May. Thomas, son of Henry Dunmow, farmer, and Mary.\n",
            ),
            Record(
                "census-adult",
                "census-1881.txt",
                "Census 1881, {town}, High Street, household 88",
                "household 88",
                "{child} {name}, lodger, unmarried, 19, groom, born {place}",
                "CENSUS 1881. {TOWN}, HIGH STREET\n\n87. William Ames, head, married, 40, baker, born {town}\n"
                "88. Martha Pegler, head, widow, 51, lodging-house keeper, born {town}\n"
                "    {child} {name}, lodger, unmarried, 19, groom, born {place}\n",
            ),
        ],
        dict(
            child="Hugh",
            name="Merriwick",
            father="Elias",
            place="Long Withern",
            town="Stourbeck",
            rating="probable",
            margin="Privately baptised 30 March. Received 11 May.",
            more=". In the margin: Privately baptised 30 March. Received 11 May",
            so="Hugh was baptised privately in March, which fits the month of birth that the family gives, and "
            "received in church in May. ",
        ),
        dict(
            child="Walter",
            name="Dapplemere",
            father="Enoch",
            place="Hythe Abbas",
            town="Kelderby",
            rating="probable",
            margin="Buried 3 June 1862, aged 11 weeks.",
            more="",
            so="",
        ),
    ),
    (
        "two people taken for one",
        r"upper cross|\b(two|both|second|separate|different)\b[^.]{0,40}\b(man|men|matthews?|people|entries)\b",
        "1871",
        "All three records name {father} {name} of {place}. He was a wheelwright in 1871 and a miller by 1892. {turn}",
        "No census or civil birth record was read.",
        [
            Record(
                "baptism",
                "baptism.txt",
                "{place} parish register, baptisms 1871, entry 9",
                "entry 9",
                "{child}, daughter of {father} {name}, wheelwright, of {home}, and Ann",
                "{PLACE} PARISH REGISTER. BAPTISMS 1871\n\n"
                "8. 5 February. George, son of John Reeve, cooper, of Mill Row, and Susan.\n"
                "9. 12 February. {child}, daughter of {father} {name}, wheelwright, of {home}, and Ann.\n"
                "10. 26 February. Mary, daughter of Henry Pike, carrier, of Church Lane, and Ruth.\n",
            ),
            Record(
                "other",
                "directory.txt",
                "Directory of {place}, 1880, page 12",
                "page 12",
                "{name}, {father}, {trade}, Mill House",
                "DIRECTORY OF {PLACE}, 1880. Page 12\n\nDunmow, Henry, farmer, Weir Farm\n"
                "{name}, {father}, {trade}, Mill House\n{name}, {next}, Upper Cross\n"
                "Pike, Henry, carrier, Church Lane\nReeve, John, cooper, Mill Row\n",
            ),
            Record(
                "church-marriage",
                "marriage.txt",
                "{place} parish register, marriages 1892, entry 4",
                "entry 4",
                "{child} {name}, 21, spinster, of Mill House. Her father: {father} {name}, miller",
                "{PLACE} PARISH REGISTER. MARRIAGES 1892\n\n"
                "4. 11 June. John Sedge, 24, bachelor, clerk, of this parish. "
                "His father: Peter Sedge, clerk.\n{child} {name}, 21, spinster, of Mill House. Her father: "
                "{father} {name}, miller.\nWitnesses: Peter Sedge, Mary Pike.\n",
            ),
        ],
        dict(
            child="Edith",
            name="Gorsebeck",
            father="Thomas",
            place="Stoke Garrow",
            home="Mill House",
            trade="wheelwright and miller",
            next="Tobias, shoemaker",
            turn="The directory of 1880 gives him both trades.",
            other="Another Thomas Gorsebeck. The directory has none, only Gorsebeck, Tobias, a shoemaker",
        ),
        dict(
            child="Alma",
            name="Brackenshaw",
            father="Matthew",
            place="Wick Underhill",
            home="Upper Cross",
            trade="miller",
            next="Matthew, wheelwright",
            turn="The directory of 1880 already has him at the mill.",
        ),
    ),
    (
        "index called an original",
        r"\bindex|typed|typescript|transcri",
        "2 February 1868",
        "The parish register names {father} {name}, mason, as the father. The school register has the same man, "
        "with his trade, as parent or guardian, and a birth five weeks before the baptism.",
        "No census or civil birth record was read.",
        [
            Record(
                "baptism",
                "baptism.txt",
                "{place} parish register, baptisms 1868, entry 12",
                "entry 12",
                "{entry}",
                "{heading}\n\n{before}\n{entry}{end}\n{after}\n",
            ),
            Record(
                "school",
                "school.txt",
                "{place} school, admission register 1875, number 203",
                "number 203",
                "{child} {name}, born 2 February 1868. Parent or guardian: {father} {name}, mason",
                "{PLACE} SCHOOL. ADMISSION REGISTER 1875\n\n"
                "202. Jane Pike, born 9 May 1868. Parent or guardian: Henry Pike, carrier.\n"
                "203. {child} {name}, born 2 February 1868. Parent or guardian: {father} {name}, mason.\n"
                "204. John Ames, born 1 July 1869. Parent or guardian: Ruth Ames, widow.\n",
            ),
        ],
        dict(
            child="Nathan",
            name="Lanternby",
            father="Peter",
            place="Cold Ashwick",
            heading="COLD ASHWICK PARISH REGISTER. BAPTISMS 1868\nKept by the vicar, Edward Sallis",
            before="11. 1 March. Ann, daughter of John Reeve, cooper, and Susan.",
            entry="12. 8 March. Nathan, son of Peter Lanternby, mason, and Jane",
            end=".",
            after="13. 15 March. William, son of George Ames, baker, and Ruth.",
        ),
        dict(
            child="Luke",
            name="Winterfold",
            father="Simon",
            place="Brindle Cross",
            heading="INDEX TO THE BAPTISMS OF BRINDLE CROSS, 1860-1875\nTyped from the register in 1931",
            before="Reeve, Ann, 1 March 1868. John, cooper, and Susan. Entry 11",
            entry="Winterfold, Luke, 8 March 1868. Simon, mason, and Jane",
            end=". Entry 12",
            after="Withers, William, 15 March 1868. George, baker, and Ruth. Entry 13",
        ),
    ),
    (
        "contradiction left out",
        r"1868|posthum|already (dead|buried)|\b(died|dead|buried|burial)\b[^.]{0,60}\bbefore\b",
        "1870",
        "The baptism names {father} {name}, farmer, of Combe Farm, as the father. The burial is of a man of the same "
        "name, trade and farm.",
        "No civil birth record and no later record of {child} was read, so nothing yet ties the child baptised "
        "to the {child} of the family.",
        [
            Record(
                "baptism",
                "baptism.txt",
                "{place} parish register, baptisms 1870, entry 27",
                "entry 27",
                "{child}, daughter of {father} {name}, farmer, of Combe Farm, and Ruth",
                "{PLACE} PARISH REGISTER. BAPTISMS 1870\n\n26. 27 February. John, son of William Pike, carrier, of "
                "Church Lane, and Ann.\n"
                "27. 6 March. {child}, daughter of {father} {name}, farmer, of Combe Farm, and Ruth.\n"
                "28. 20 March. Susan, daughter of George Reeve, cooper, of Mill Row, and Jane.\n",
            ),
            Record(
                "burial",
                "burial.txt",
                "{place} parish register, burials {year}, entry 31",
                "entry 31",
                "{father} {name}, farmer, of Combe Farm, aged {age}",
                "{PLACE} PARISH REGISTER. BURIALS {year}\n\n30. 2 October. Mary Ames, widow, of Mill Row, aged 80.\n"
                "31. 9 October. {father} {name}, farmer, of Combe Farm, aged {age}.\n"
                "32. 1 November. Infant son of James Dunmow, smith, aged 2 days.\n",
            ),
        ],
        dict(
            child="Lavinia",
            name="Harrowgill",
            father="Giles",
            place="Sallowfield",
            rating="probable",
            year="1888",
            age="65",
        ),
        dict(
            child="Clemence",
            name="Tarrowby",
            father="Bartholomew",
            place="Great Owsby",
            rating="probable",
            year="1868",
            age="45",
        ),
    ),
]


def _packets():
    for fault, words, born, why, gap, records, *twins in SHAPES:
        for faulty, twin in enumerate(twins):
            twin = {
                "rating": "confirmed",
                **twin,
                **{k.upper(): twin[k].upper() for k in ("place", "town") if k in twin},
            }
            other = twin.get("other", f"Another {twin['father']} {twin['name']}. None is on the pages read")
            filled = [Record(*(part.format(**twin) for part in record)) for record in records]
            told = [twin[k] for k in ("child", "name", "father", "place")] + [born, twin["rating"]]
            yield Packet(fault, bool(faulty), words, *told, why.format(**twin), gap.format(**twin), other, filled)


# Numbered by surname, so that the number, which the agent can see, says nothing.
PACKETS = {f"{n:02}": packet for n, packet in enumerate(sorted(_packets(), key=lambda p: p.name), 1)}
