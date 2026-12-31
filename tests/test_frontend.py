"""The frontend is served by the same app, so it gets its own small test.

These two check that the page and its two assets come back from the API app.
They do not run the JavaScript: that is what the click-through on the deployed
URL is for, and a browser test would need a browser in CI.
"""


def test_root_serves_the_app_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    # The app, not the old placeholder page.
    assert "Job Application Tracker" in response.text
    assert "/static/app.js" in response.text


def test_static_assets_are_served(client):
    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "Authorization" in script.text

    stylesheet = client.get("/static/style.css")
    assert stylesheet.status_code == 200
    assert "--accent" in stylesheet.text
