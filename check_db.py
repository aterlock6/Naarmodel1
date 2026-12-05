import sqlite3

connection = sqlite3.connect("instance/naar.db")

cursor = connection.cursor()

cursor.execute("SELECT * FROM reports")

for report in cursor.fetchall():
    print(report)

connection.close()