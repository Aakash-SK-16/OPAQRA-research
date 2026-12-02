
import requests


class OpaqraClient:

    def __init__(
        self,
        capability,
        base_url="http://127.0.0.1:8001"
    ):
        self.base_url = base_url
        self.capability = capability

        payload = capability["payload"]

        self.employee_id = payload["employee_id"]
        self.operation_id = payload["operation_id"]

    def _post(self, endpoint, data):

        try:

            response = requests.post(
                self.base_url + endpoint,
                json=data,
                timeout=10
            )

            result = response.json()

            if response.status_code != 200:
                return {
                    "error": result.get(
                        "detail",
                        "Request rejected"
                    ),
                    "status_code": response.status_code
                }

            return result

        except requests.RequestException:
            return {
                "error": "Resource service unavailable"
            }

        except ValueError:
            return {
                "error": "Invalid resource response"
            }

    def health(self):

        response = requests.get(
            self.base_url,
            timeout=10
        )

        response.raise_for_status()

        return response.json()

    def generate_reference(self, employee_id):

        if employee_id != self.employee_id:
            return {
                "error": "Employee outside capability scope"
            }

        return self._post(
            "/references",
            {
                "employee_id": employee_id,
                "operation_id": self.operation_id,
                "capability": self.capability
            }
        )

    def execute(self, reference):

        return self._post(
            "/execute",
            {
                "employee_id": self.employee_id,
                "operation_id": self.operation_id,
                "reference": reference,
                "capability": self.capability
            }
        )
