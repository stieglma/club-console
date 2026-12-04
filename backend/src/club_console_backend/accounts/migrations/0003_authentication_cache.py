from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_accesslock_grouppolicy_grouprole_securityaudit_and_more")
    ]
    operations = [
        migrations.RunSQL(
            sql="""CREATE TABLE authentication_cache (
                cache_key varchar(255) NOT NULL PRIMARY KEY,
                value text NOT NULL,
                expires timestamp with time zone NOT NULL
            );
            CREATE INDEX authentication_cache_expires ON authentication_cache (expires);""",
            reverse_sql="DROP TABLE authentication_cache",
        ),
    ]
