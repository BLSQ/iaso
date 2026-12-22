from django.db import connection


PROFILE_ID_OFFSET = 1000


class DistinctProfileAndUserIdsMixin:
    """
    Moves the profile id sequence ahead of the user id sequence.

    On a fresh test database both sequences grow together, so a profile id often equals its user id
    and a check comparing one with the other passes by chance.
    """

    @classmethod
    def setUpClass(cls):
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT setval(
                    pg_get_serial_sequence('iaso_profile', 'id'),
                    GREATEST(
                        nextval(pg_get_serial_sequence('iaso_profile', 'id')),
                        nextval(pg_get_serial_sequence('auth_user', 'id'))
                    ) + %s
                )
                """,
                [PROFILE_ID_OFFSET],
            )
        super().setUpClass()
