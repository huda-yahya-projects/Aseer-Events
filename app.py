from flask import Flask, render_template, request

app = Flask(__name__)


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
        "description": "حفل غنائي للفنان محمد حماقي ضمن فعاليات صيف عسير.",
        "image": "hamaki.jpeg",
        "link": "#"
    },

    {
        "id": 2,
        "name": "نَفَس",
        "category": "مغامرات وطبيعة",
        "date": "9 July - 31 August",
        "city": "Abha",
        "location": "أبها",
        "description": "تجربة موسمية تجمع بين الطبيعة والترفيه، وتتضمن مسار هايكنج وسط الأجواء الجبلية.",
        "image": "nafas.jpeg",
        "link": "#"
    },

    {
        "id": 3,
        "name": "سڤن أبها",
        "category": "ترفيه",
        "date": "Ongoing",
        "city": "Abha",
        "location": "أبها",
        "description": "وجهة ترفيهية تضم تجارب وألعابًا وأنشطة متنوعة للعائلات والشباب والزوار.",
        "image": "seven-abha.jpeg",
        "link": "#"
    }

]


# =========================
# Home + Search
# =========================

@app.route("/")
def home():

    search = request.args.get("search", "").strip().lower()
    category = request.args.get("category", "").strip()
    city = request.args.get("city", "").strip()

    filtered_events = events

    # Search by event name
    if search:
        filtered_events = [
            event for event in filtered_events
            if search in event["name"].lower()
        ]

    # Filter by category
    if category:
        filtered_events = [
            event for event in filtered_events
            if event["category"] == category
        ]

    # Filter by city
    if city:
        filtered_events = [
            event for event in filtered_events
            if event["city"] == city
        ]

    return render_template(
        "index.html",
        events=filtered_events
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

    return render_template(
        "event.html",
        event=event
    )


# =========================
# Run App
# =========================

if __name__ == "__main__":
    app.run(debug=True)