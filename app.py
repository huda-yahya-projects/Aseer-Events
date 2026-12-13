from flask import Flask, render_template, request, redirect
import sqlite3

app = Flask(__name__)

DB_PATH = "/tmp/aseer_events.db"


# =========================
# Database
# =========================

def init_db():

    conn = sqlite3.connect(DB_PATH)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER NOT NULL,
            rating INTEGER NOT NULL,
            comment TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


init_db()


# =========================
# Events Data
# =========================

events = [

    {
        "id": 1,
        "name": "حفل محمد حماقي",
        "category": "حفلات",
        "date": "14 August",
        "city": "Abha",
        "location": "مسرح طلال مداح - قرية المفتاحة، أبها",
        "map_link": "https://www.google.com/maps/search/مسرح+طلال+مداح+قرية+المفتاحة+أبها",
        "description": "حفل غنائي للفنان محمد حماقي ضمن فعاليات صيف عسير.",
        "image": "hamaki.jpeg",
        "link": "#"
    },

    {
        "id": 2,
        "name": "نَفَس",
        "category": "فعاليات",
        "date": "9 July - 31 August",
        "city": "Abha",
        "location": "أبها",
        "map_link": "https://maps.app.goo.gl/jweoRosAKqqXJXSk7?g_st=ic",
        "description": "فعالية موسمية تجمع بين التجارب والترفيه في أجواء عسير.",
        "image": "nafas.jpeg",
        "link": "#"
    },

    {
        "id": 3,
        "name": "سڤن أبها",
        "category": "فعاليات",
        "date": "Ongoing",
        "city": "Abha",
        "location": "أبها",
        "map_link": "https://maps.app.goo.gl/2eQRvjPPQR1TFjcx7?g_st=ic",
        "description": "وجهة ترفيهية تضم تجارب وأنشطة متنوعة للعائلات والشباب والزوار.",
        "image": "seven-abha.jpeg",
        "link": "#"
    },

    {
        "id": 4,
        "name": "حفل عايض وأميمة طالب",
        "category": "حفلات",
        "date": "21 August",
        "city": "Abha",
        "location": "مسرح طلال مداح - قرية المفتاحة، أبها",
        "map_link": "https://www.google.com/maps/search/مسرح+طلال+مداح+قرية+المفتاحة+أبها",
        "description": "ليلة استثنائية تجمع الفنان عايض والفنانة أميمة طالب ضمن فعاليات صيف عسير.",
        "image": "ayed-omaimah.jpeg",
        "link": "#"
    }

]


# =========================
# Home + Filter
# =========================

@app.route("/")
def home():

    category = request.args.get("category", "").strip()

    filtered_events = events

    if category:

        filtered_events = [
            event
            for event in filtered_events
            if event["category"] == category
        ]

    return render_template(
        "index.html",
        events=filtered_events,
        category=category
    )


# =========================
# Event Details
# =========================

@app.route("/event/<int:event_id>")
def event_details(event_id):

    event = next(
        (event for event in events if event["id"] == event_id),
        None
    )

    if event is None:
        return "Event not found", 404

    conn = sqlite3.connect(DB_PATH)

    conn.row_factory = sqlite3.Row

    event_feedbacks = conn.execute(
        """
        SELECT rating, comment, created_at
        FROM feedback
        WHERE event_id = ?
        ORDER BY created_at DESC
        """,
        (event_id,)
    ).fetchall()

    conn.close()

    average_rating = 0

    if event_feedbacks:

        average_rating = round(
            sum(item["rating"] for item in event_feedbacks)
            / len(event_feedbacks),
            1
        )

    return render_template(
        "event.html",
        event=event,
        feedbacks=event_feedbacks,
        average_rating=average_rating
    )


# =========================
# Submit Feedback
# =========================

@app.route(
    "/event/<int:event_id>/feedback",
    methods=["POST"]
)
def submit_feedback(event_id):

    rating = request.form.get("rating")
    comment = request.form.get("comment", "").strip()

    if rating:

        conn = sqlite3.connect(DB_PATH)

        conn.execute(
            """
            INSERT INTO feedback
            (event_id, rating, comment)
            VALUES (?, ?, ?)
            """,
            (
                event_id,
                int(rating),
                comment
            )
        )

        conn.commit()
        conn.close()

    return redirect(f"/event/{event_id}")


# =========================
# Run App
# =========================

if __name__ == "__main__":

    app.run(debug=True)
