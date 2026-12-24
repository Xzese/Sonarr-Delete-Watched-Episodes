"""Bounded HTTP calls without mutation retries or redirects."""


def create_sonarr_client(url, key):
    import requests
    from pyarr import SonarrAPI

    class CheckedSession(requests.Session):
        def request(self, method, url, **kwargs):
            kwargs["timeout"] = (5, 30)
            kwargs["allow_redirects"] = False
            response = super().request(method, url, **kwargs)
            # pyarr 5.2.0 only rejects selected HTTP error codes. Reject every
            # unexpected status before the SDK can treat a DELETE as successful.
            expected = {"PUT": {200, 202, 204}, "DELETE": {200, 204}}.get(method.upper(), {200})
            if response.status_code not in expected:
                raise requests.HTTPError("Unexpected Sonarr HTTP status.", response=response)
            return response

    class CleanupSonarrAPI(SonarrAPI):
        def upd_episode(self, id_, data):
            # Cleanup verifies the resulting state separately. A successful PUT
            # can return an empty body, which PyArr expects to be a list or dict.
            self.session.put(
                self._request_url(f"episode/{id_}", self.ver_uri),
                headers={"X-Api-Key": self.api_key},
                json=data,
                auth=self.auth,
            )

    client = CleanupSonarrAPI(url, key)
    client.session.close()
    client.session = CheckedSession()
    return client
