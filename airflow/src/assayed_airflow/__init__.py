"""Apache Airflow provider that reads the published capability data through assayed."""

__version__ = "0.1.0"

PACKAGE_NAME = "airflow-provider-assayed"
CONNECTION_TYPE = "assayed"


def get_provider_info():
    """Provider metadata, read by Airflow through the apache_airflow_provider entry point."""
    return {
        "package-name": PACKAGE_NAME,
        "name": "Assayed",
        # The purpose sentence, set by Everyday AI Ltd on 17 December 2026; keep it verbatim.
        "description": (
            "The Assayed provider brings into Airflow a structured reading of how each agent payment "
            "method works, and of what happens when a payment on it goes wrong."
        ),
        "connection-types": [
            {
                "connection-type": CONNECTION_TYPE,
                "hook-class-name": "assayed_airflow.hooks.assayed.AssayedHook",
                "hook-name": "Assayed capability data",
            }
        ],
    }
