import pytest
from autoledge.models import Alert
from tests.support import client, CurrentUser

# Get alerts
def test_get_alerts(client, auth_headers):
    response = client.get("/businesses/test-business-id/alerts", headers=auth_headers)
    assert response.status_code == 200
    assert "alerts" in response.json()

# Get unread alerts
def test_get_unread_alerts(client, auth_headers):
    response = client.get("/businesses/test-business-id/alerts?is_read=false", headers=auth_headers)
    assert response.status_code == 200
    assert "alerts" in response.json()

# Mark alert as read
def test_mark_as_read_alerts(client, auth_headers, alert_id):
    response = client.patch(f"/businesses/test-business-id/alerts/{alert_id}", headers=auth_headers)
    assert response.status_code == 200

# Delete alert
def test_delete_alerts(client, auth_headers, alert_id):
    response = client.delete(f"/businesses/test-business-id/alerts/{alert_id}", headers=auth_headers)
    assert response.status_code == 200
