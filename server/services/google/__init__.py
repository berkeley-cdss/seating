import re
import itertools
import json
import base64
from functools import cache

from apiclient import errors
from flask import current_app
from server.typings.enum import GcpSaCredType
from server.typings.exception import GcpError

import google.auth
from google.oauth2 import service_account
from googleapiclient.discovery import build


@cache
def _get_credentials():
    """
    Returns the credentials for the Google Sheets API, loaded once per process.
    """
    SCOPES = ['https://www.googleapis.com/auth/spreadsheets.readonly']
    cred_type = current_app.config.get('GCP_SA_CRED_TYPE')
    credentials = None
    if cred_type == GcpSaCredType.FILE.value:
        credentials = service_account.Credentials.from_service_account_file(
            current_app.config.get('GCP_SA_CRED_FILE'), scopes=SCOPES)
    elif cred_type == GcpSaCredType.ENV.value:
        decoded_credentials = base64.b64decode(current_app.config.get('GCP_SA_CRED_VALUE'))
        service_account_info = json.loads(decoded_credentials)
        credentials = service_account.Credentials.from_service_account_info(
            service_account_info, scopes=SCOPES)
    elif cred_type == GcpSaCredType.RUNTIME.value:
        # the account the app runs as, with no key to store, leak or rotate: on Cloud Run, the
        # service's own service account, which each sheet the app reads is shared with
        credentials, _ = google.auth.default(scopes=SCOPES)
    else:
        raise GcpError('Invalid GCP_SA_CRED_TYPE')
    if not credentials:
        raise GcpError('Invalid GCP credentials')
    return credentials


def _get_spreadsheet_service():
    """
    Returns an authorized API client service for Google Sheets API.

    Built on each call rather than cached: the client's HTTP layer (httplib2) isn't thread-safe,
    and gunicorn serves requests from several threads. The credentials are shared, and building
    is cheap because the Sheets API description ships with the library.
    """
    return build('sheets', 'v4', credentials=_get_credentials(), cache_discovery=False)


def _get_spreadsheet_id(sheet_url):
    m = re.search(r'/spreadsheets/d/([a-zA-Z0-9-_]+)', sheet_url)
    if not m or not m.group(1):
        raise GcpError('Enter a Google Sheets URL')
    return m.group(1)


def get_spreadsheet_tabs(sheet_url):
    spreadsheet_id = _get_spreadsheet_id(sheet_url)
    try:
        sheet_metadata = _get_spreadsheet_service().spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
        sheets = sheet_metadata.get('sheets', '')
        return [sheet['properties']['title'] for sheet in sheets]
    except errors.HttpError as e:
        raise GcpError(e._get_reason())


def get_spreadsheet_tab_content(sheet_url, tab_name):
    spreadsheet_id = _get_spreadsheet_id(sheet_url)
    try:
        result = _get_spreadsheet_service().spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range=tab_name).execute()
    except errors.HttpError as e:
        raise GcpError(e._get_reason())
    values = result.get('values', [])

    if not values:
        raise GcpError('Sheet is empty')
    headers = [h.lower() for h in values[0]]
    # the Sheets API leaves off a row's trailing blank cells, so a short row has '' in the rest; cells
    # past the last header have no column, and are dropped rather than read as a column named ''
    rows = [
        {k: v for k, v in itertools.zip_longest(headers, row[:len(headers)], fillvalue='')}
        for row in values[1:]
    ]
    if len(set(headers)) != len(headers):
        raise GcpError('Headers must be unique')
    elif not all(re.match(r'[a-z0-9]+', h) for h in headers):
        raise GcpError('Headers must consist of letters and numbers')
    return headers, rows
