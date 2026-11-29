"""Hand-labelled triage cases for Restful-Booker. `labels` lists every acceptable answer.

How to read a case: ex(request name, method, url, status code returned, failed assertion, error message,
response body, rules that apply, EXPECTED answer(s), reason, ...optional extras).
The AI sees everything except the expected answer and the reason.
"""

RULES_UPDATE = {"expect_status": 200, "auth_required": True,
                "rules": ["Response reflects all updated fields", "Without auth returns 403",
                          "Non-existent id should return 404"]}
RULES_GET = {"expect_status": 200, "response_type": "array",
             "rules": ["Each item has a numeric bookingid", "List is not empty (API seeds 10 records)"]}
RULES_CREATE = {"expect_status": 200, "response_fields": {"bookingid": "number", "booking": "object"},
                "rules": ["Response booking matches request body", "totalprice is a positive number"]}
RULES_AUTH = {"expect_status": 200, "response_fields": {"token": "string"},
              "rules": ["Valid credentials return a non-empty token"]}
GLOBAL = {"max_response_time_ms": 2000, "content_type": "application/json"}


BOOKING = '{"firstname": "Jim", "lastname": "Brown", "totalprice": 111, "depositpaid": true, "bookingdates": {"checkin": "2018-01-01", "checkout": "2019-01-01"}}'

RULES_GET_ONE = {"expect_status": 200,
                 "rules": ["Returns the booking for an existing id",
                           "Non-existent id returns 404",
                           "Data resets every 10 minutes; ids from earlier runs disappear"]}


def ex(name, method, url, status, assertion, error, body, rules, labels, why, rt=120, request_error=None,
       request_body=None):
    return {
        "inputs": {
            "execution": {"name": name, "method": method, "url": url, "status_code": status,
                          "response_time": rt, "request_error": request_error, "response_excerpt": body,
                          "request_body": request_body,
                          "assertions": [{"name": assertion, "passed": False, "error": error}]},
            "rules": {"global": GLOBAL, "requests": {name: rules}},
        },
        "outputs": {"labels": labels, "why": why},
    }


CASES = [
    # =====================================================================
    # REAL DEFECTS: the API itself is broken. Correct answer: defect
    # =====================================================================

    # Case 1: Missing booking gives the wrong error
    #   What we did:   updated booking 999999, which doesn't exist
    #   What happened: 405 Method Not Allowed
    #   Expected:      defect, because the rules say a missing id must return 404
    ex("Update Booking", "PUT", "https://restful-booker.herokuapp.com/booking/999999", 405,
       "Non-existent booking returns 404", "expected response to have status code 404 but got 405",
       "Method Not Allowed", RULES_UPDATE, ["defect"], "Rule says 404 for a missing id; API returns 405."),

    # Case 2: The server crashes
    #   What we did:   asked for the list of bookings
    #   What happened: 500 Internal Server Error
    #   Expected:      defect, because a basic read endpoint must not fail on the server
    ex("Get Booking IDs", "GET", "https://restful-booker.herokuapp.com/booking", 500,
       "Status code is 200", "expected response to have status code 200 but got 500",
       '{"error": "Internal Server Error"}', RULES_GET, ["defect"], "Server error on a core read endpoint."),

    # Case 3: The API loses data we sent
    #   What we did:   created a booking with totalprice 111 (request_body = BOOKING)
    #   What happened: 200 OK, but the saved booking shows totalprice 0
    #   Error reads:   "expected 0 to deeply equal 111" = actual 0, expected 111
    #   Expected:      defect, because the API silently changed our data
    ex("Create Booking", "POST", "https://restful-booker.herokuapp.com/booking", 200,
       "Response booking matches request body", "expected 0 to deeply equal 111",
       '{"bookingid": 12, "booking": {"firstname": "Jim", "totalprice": 0}}', RULES_CREATE, ["defect"],
       "API drops totalprice sent in the request.", request_body=BOOKING),

    # Case 4: Wrong data type
    #   What we did:   asked for the list of bookings
    #   What happened: 200 OK, but ids came back as text ("12") instead of numbers (12)
    #   Expected:      defect, because the rules say every bookingid must be a number
    ex("Get Booking IDs", "GET", "https://restful-booker.herokuapp.com/booking", 200,
       "Each item has numeric bookingid", "expected '12' to be a number",
       '[{"bookingid": "12"}, {"bookingid": "7"}]', RULES_GET, ["defect"], "IDs returned as strings."),

    # =====================================================================
    # WRONG ASSERTIONS: the API is fine, the test is wrong. Correct answer: bad_assertion
    # =====================================================================

    # Case 5: Test expects the wrong status code
    #   What we did:   logged in with valid credentials
    #   What happened: 200 OK with a token
    #   Expected:      bad_assertion, because the rules say 200, but the test expects 201
    ex("Auth", "POST", "https://restful-booker.herokuapp.com/auth", 200,
       "Status code is 201", "expected response to have status code 201 but got 200",
       '{"token": "***REDACTED***"}', RULES_AUTH, ["bad_assertion"], "Rules say 200; assertion expects 201."),

    # Case 6: Test is too strict about the Content-Type
    #   What we did:   logged in
    #   What happened: Content-Type was "application/json; charset=utf-8"
    #   Expected:      bad_assertion, because the test demands exactly "application/json"
    #                  and fails on the normal charset suffix
    ex("Auth", "POST", "https://restful-booker.herokuapp.com/auth", 200,
       "Content-Type is application/json", "expected 'application/json; charset=utf-8' to equal 'application/json'",
       '{"token": "***REDACTED***"}', RULES_AUTH, ["bad_assertion"], "Exact match ignores the charset suffix."),

    # Case 7: Test has a hardcoded value
    #   What we did:   updated a booking with firstname "Jim" (request_body = BOOKING)
    #   What happened: 200 OK, and the API returned "Jim", exactly what we sent
    #   Error reads:   "expected 'Jim' to deeply equal 'James'" = actual Jim, expected James
    #   Expected:      bad_assertion, because the test hardcodes "James" instead of
    #                  comparing with what the request sent
    ex("Update Booking", "PUT", "https://restful-booker.herokuapp.com/booking/5", 200,
       "Response reflects all updated fields", "expected 'Jim' to deeply equal 'James'",
       BOOKING, RULES_UPDATE, ["bad_assertion"],
       "Assertion hardcodes James; the request sent Jim and the API returned Jim.", request_body=BOOKING),

    # =====================================================================
    # ENVIRONMENT: setup or infrastructure problem, not the API logic. Correct answer: environment
    # =====================================================================

    # Case 8: No connection at all
    #   What we did:   tried to log in
    #   What happened: no response; the connection was refused (ECONNREFUSED)
    #   Expected:      environment, because we never reached the API, so we can't judge it
    ex("Auth", "POST", "https://restful-booker.herokuapp.com/auth", None,
       "Status code is 200", "connect ECONNREFUSED", None, RULES_AUTH, ["environment"],
       "No response at all.", rt=None, request_error="connect ECONNREFUSED 127.0.0.1:443"),

    # Case 9: The hosting service is down
    #   What we did:   asked for the list of bookings
    #   What happened: 503, with a Heroku "Application Error" page, after 30 seconds
    #   Expected:      environment, because the hosting platform is down, not the API code
    ex("Get Booking IDs", "GET", "https://restful-booker.herokuapp.com/booking", 503,
       "Status code is 200", "expected response to have status code 200 but got 503",
       "<html><title>Application Error</title>Heroku | Application error</html>", RULES_GET,
       ["environment"], "Hosting platform error page, service down.", rt=30000),

    # Case 10: Login token missing
    #   What we did:   updated a booking (needs login)
    #   What happened: 403 Forbidden
    #   Expected:      environment or test_data (both accepted), because the API correctly
    #                  rejected us; credentials or the token weren't set up
    ex("Update Booking", "PUT", "https://restful-booker.herokuapp.com/booking/5", 403,
       "Status code is 200", "expected response to have status code 200 but got 403", "Forbidden",
       RULES_UPDATE, ["environment", "test_data"],
       "Auth required and the request was rejected: credentials or token not set in the environment."),

    # =====================================================================
    # TEST DATA: we used old or invalid data. Correct answer: test_data
    # =====================================================================

    # Case 11: Booking from an old run no longer exists
    #   What we did:   fetched booking 4543, an id saved from an earlier run
    #   What happened: 404 Not Found
    #   Expected:      test_data, because Restful-Booker wipes data every 10 minutes and
    #                  404 is the correct, documented answer for a missing id
    ex("Get Booking", "GET", "https://restful-booker.herokuapp.com/booking/4543", 404,
       "Status code is 200", "expected response to have status code 200 but got 404", "Not Found",
       RULES_GET_ONE, ["test_data"],
       "Id came from an earlier run and was wiped by the reset; 404 is the documented behaviour."),

    # Case 12: We sent an incomplete booking
    #   What we did:   created a booking with only a first name
    #   What happened: 400 Bad Request
    #   Expected:      test_data or inconclusive (both accepted), because the API correctly
    #                  rejected incomplete data
    ex("Create Booking", "POST", "https://restful-booker.herokuapp.com/booking", 400,
       "Status code is 200", "expected response to have status code 200 but got 400", "Bad Request",
       RULES_CREATE, ["test_data", "inconclusive"], "Request body is missing required fields.",
       request_body='{"firstname": "Jim"}'),

    # =====================================================================
    # NOT ENOUGH EVIDENCE: the cause can't be pinned down. Several answers accepted
    # =====================================================================

    # Case 13: 200 OK but the body isn't valid JSON
    #   What we did:   asked for the list of bookings
    #   What happened: 200 OK, but the body was empty or HTML, so it couldn't be read as JSON
    #   Expected:      inconclusive, environment or defect (all accepted), because the
    #                  evidence doesn't show which one it is
    ex("Get Booking IDs", "GET", "https://restful-booker.herokuapp.com/booking", 200,
       "Response is an array", "JSONError: Unexpected token '<' at 1:1", "", RULES_GET,
       ["inconclusive", "environment", "defect"], "Empty or HTML body with 200, cause unclear."),
]