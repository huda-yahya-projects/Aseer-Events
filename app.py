import os
from flask import abort, redirect, render_template, request
from backend import db
from backend.config import SOCIAL_LINKS
from backend.init import create_app
from backend.site_settings import read_settings

app = create_app()

# =========================
# Home + Filter
# =========================

@app.route("/")
def home():

    category = request.args.get("category", "").strip()

    filtered_events = db.get_events(category)
    all_events = db.get_events()
    ratings = db.get_rating_summary()

    landscape = "images/aseer-landscape.jpg"
    if not app.config["DATABASE_URL"] and not os.path.exists(os.path.join(app.static_folder, landscape)):
        landscape = None

    return render_template(
        "index.html",
        hero=read_settings(),
        events=filtered_events,
        all_events=all_events,
        category=category,
        categories=db.categories(),
        cities=db.cities(),
        social=SOCIAL_LINKS,
        ratings=ratings,
        landscape=landscape,
    )


# =========================
# Event Details
# =========================

@app.route("/event/<int:event_id>")
def event_details(event_id):

    event = db.get_event(event_id)

    if event is None:
        return "Event not found", 404

    event_feedbacks = db.get_event_feedback(event_id)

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
        average_rating=average_rating,
        cities=db.cities()
    )


# =========================
# Submit Feedback
# =========================

@app.route("/event/<int:event_id>/feedback", methods=["POST"])
def submit_feedback(event_id):

    if db.get_event(event_id) is None:
        abort(404)

    rating = request.form.get("rating", type=int)
    comment = request.form.get("comment", "").strip()

    if not rating or not 1 <= rating <= 5 or len(comment) > 500:
        abort(400)
    else:
        db.add_feedback(event_id, rating, comment)

    return redirect(f"/event/{event_id}")


# =========================
# Run App
# =========================

if __name__ == "__main__":

    app.run(
        debug=not app.config["DATABASE_URL"] and os.environ.get("FLASK_DEBUG") == "1"
    )
