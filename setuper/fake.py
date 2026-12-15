import csv
import os.path

from random import randint


with open(os.path.join(os.path.dirname(__file__), "data", "persons.csv")) as csv_file:
    reader = csv.DictReader(csv_file)
    persons = list(reader)

persons_max = len(persons) - 1


def fake_person():
    lastname = persons[randint(0, persons_max)]["lastname"]
    person = persons[randint(0, persons_max)]

    return {
        "lastname": lastname,
        "firstname": person["firstname"],
        "gender": person["gender"],
        "age_in_months": randint(0, 50),
    }
