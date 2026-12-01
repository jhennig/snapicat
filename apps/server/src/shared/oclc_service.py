import asyncio
import logging
from typing import List, Dict, Any, Optional
import re
import requests
from requests import Request, Session
from datetime import datetime
import uuid
import os
from urllib.parse import quote
import time

from .oclc_token_manager import OCLCTokenManager
from .constants import (
    OCLC_API_BASE_URL, BATCH_SIZE,
    DEFAULT_HEADERS, ERROR_MESSAGES
)

class OCLCService:
    """Service for interacting with OCLC API"""
    def __init__(self, token_manager: OCLCTokenManager):
        self.token_manager = token_manager
        self.wskey = os.environ.get('OCLC_WSKEY')
        self.secret = os.environ.get('OCLC_SECRET')
        self._correlation_id = str(uuid.uuid4())
        self.row_id = 0
        self.api_usage = None
        self._max_retries = 3
        self._retry_delay = 1  # seconds
        # Bounded concurrency for parallel HTTP calls
        self._concurrency_limit = 8
        self._sem = asyncio.Semaphore(self._concurrency_limit)

        if not self.wskey or not self.secret:
            raise ValueError(ERROR_MESSAGES['MISSING_CREDENTIALS'])

    async def batch_search(self, search_criteria: List[Dict[str, Any]], append_query: str, sorting_order: str, isRefining: bool) -> List[Dict[str, Any]]:
        """Perform batch search for multiple criteria"""
        results = []
        for i in range(0, len(search_criteria), BATCH_SIZE):
            batch = search_criteria[i:i + BATCH_SIZE]
            batch_results = await asyncio.gather(*[
                self._search_single_record(criteria, append_query.strip().replace('"', '\"'), sorting_order, isRefining)
                for criteria in batch
            ], return_exceptions=True)

            # Handle any exceptions in the batch
            for result in batch_results:
                if isinstance(result, dict) and 'error' in result:
                    logging.error(f"[{self._correlation_id}] Batch search error: {str(result)}")
                    if 'apiUsage' in result:
                        self.api_usage = result['apiUsage']
                        del result['apiUsage']
                    results.append(result)
                elif isinstance(result, dict) and 'statusCode' in result and result['statusCode'] == 429:
                    logging.warning(f"[{self._correlation_id}] Rate limit exceeded, for {datetime.today().isoformat()}")
                    return results, 0
                elif isinstance(result, dict) and 'data' in result:
                    self.api_usage = result.get('apiUsage')
                    results.append(result['data'])

            # Rate limiting
            if i + BATCH_SIZE < len(search_criteria):
                await asyncio.sleep(0.1)

        self.row_id = 0
        return results, self.api_usage

    async def search_single(self, criteria: Dict[str, Any], append_query: str, sorting_order: str, isRefining: bool) -> List[Dict[str, Any]]:
        """Search for a single record"""
        if not self.token_manager.can_make_request():
            raise ValueError("Insufficient API quota")

        result = await self._search_single_record(criteria, append_query.strip().replace('"', '\"'), sorting_order, isRefining)
        return [result] if result else []

    async def _search_single_record(self, criteria: Dict[str, Any], append_query: str, sorting_order: str, isRefining: bool) -> Dict[str, Any]:
        """Search for a single record using OCLC API with retry mechanism"""
        # Don't modify the original rowId if it exists
        if 'rowId' not in criteria:
            criteria['rowId'] = self.row_id
            self.row_id += 1

        # Build the query once so every retry sends the same search
        query = self._build_search_query(criteria, append_query)
        criteria['search_query'] = query
        if not query:
            return self._build_error_response(criteria, ERROR_MESSAGES['NO_SEARCH_VALUES'], isRefining)

        for attempt in range(self._max_retries):
            try:
                access_token = self.token_manager.get_shared_token()
                headers = {
                    **DEFAULT_HEADERS,
                    'Authorization': f'Bearer {access_token}'
                }

                logging.info(f"[{self._correlation_id}] Query: {query}")

                url = f'{OCLC_API_BASE_URL}/search/brief-bibs?q={query}&orderBy={sorting_order}'


                session = Session()

                request = Request('GET', url, headers=headers)
                prepared_request = session.prepare_request(request)
                prepared_request.url = prepared_request.url

                async with self._sem:
                    response = await asyncio.to_thread(session.send, prepared_request, timeout=30)
                # Handle token expiration
                if response.status_code == 401:
                    if attempt < self._max_retries - 1:
                        logging.warning(f"[{self._correlation_id}] Token expired, retrying...")
                        await asyncio.sleep(self._retry_delay * (attempt + 1))
                        continue
                    else:
                        response.raise_for_status()

                response.raise_for_status()

                if int(response.headers.get('x-ratelimit-remaining-day')) == 0:
                    logging.warning(f"[{self._correlation_id}] Rate limit exceeded, for {datetime.today().isoformat()}")
                    return {
                        "statusCode": 429,
                    }

                data = response.json()

                if "numberOfRecords" in data and data["numberOfRecords"] == 0:
                    error_response = self._build_error_response(criteria, ERROR_MESSAGES['NO_RESULTS'], isRefining)
                    error_response['apiUsage'] = response.headers.get('x-ratelimit-remaining-day')
                    return error_response

                parsed_data = self._parse_search_response(data, criteria, isRefining)
                return {
                    "data": parsed_data,
                    "apiUsage": response.headers.get('x-ratelimit-remaining-day'),
                }

            except requests.exceptions.RequestException as e:
                if attempt == self._max_retries - 1:
                    logging.error(f"[{self._correlation_id}] API request failed after {self._max_retries} attempts: {str(e)}")

                    # Try to extract OCLC API error message
                    error_message = str(e)
                    if hasattr(e, 'response') and e.response is not None:
                        try:
                            error_data = e.response.json()
                            if 'detail' in error_data:
                                error_message = error_data['detail']
                            elif 'title' in error_data:
                                error_message = error_data['title']
                        except:
                            # If we can't parse the JSON, use the original error
                            pass

                    return self._build_error_response(criteria, error_message, isRefining)
                logging.warning(f"[{self._correlation_id}] API request failed (attempt {attempt + 1}/{self._max_retries}): {str(e)}")
                await asyncio.sleep(self._retry_delay * (attempt + 1))

            except Exception as e:
                logging.error(f"[{self._correlation_id}] Unexpected error: {str(e)}")
                return self._build_error_response(criteria, str(e), isRefining)

    def _build_search_query(self, criteria: Dict[str, Any], append_query: str) -> str:
        """Build an OCLC query, or return '' if there is nothing safe to search for"""
        # Fields that cannot be the first index in an OCLC query (extract base field name)
        restricted_first_fields = {'dd', 'yr', 'li', 'ln', 'll', 'mt', 'cs', 'x0', 'x4', 'l8', 'zu', 'sh', 'sg', 'pc', 'lv'}
        custom_query = (append_query or '').strip()

        # Treat "ti:Dune & pn:USA" as AND. URL parameters such as "&itemSubType=..." are unchanged.
        custom_query = re.sub(r"\s*&\s+(?=[A-Za-z][A-Za-z0-9]*[:=])", " AND ", custom_query)
        match = re.match(r"(AND|OR|NOT)\s+(.+)$", custom_query)
        operator, fragment = match.groups() if match else ('', custom_query)

        if self._contains_placeholders(fragment):
            fragment = self._build_append_query(criteria, fragment)
            if not fragment and not operator:
                return ''

        has_field_pairs = re.search(r"[A-Za-z][A-Za-z0-9]*\s*[:=]", fragment) is not None
        if operator or not has_field_pairs:
            # Use the row's values, adding the custom query when it is a fragment like "AND la:eng"
            query = self._build_query_from_criteria(criteria, restricted_first_fields)
            if query and operator and has_field_pairs:
                query = f'{query} {operator} {fragment}'
        else:
            # It's a complete query: keep the user's operators, parentheses and quotation marks
            query = fragment
            first_field = re.match(r"([A-Za-z][A-Za-z0-9]*)\s*[:=]", query)
            # With OR, adding a term at the start would change what the query means
            if first_field and first_field.group(1) in restricted_first_fields and not re.search(r"\sOR\s", query):
                query = f'kw:book AND {query}'

        return self._encode_ampersands_in_field_values(query)

    @staticmethod
    def _parse_criteria_key(key: str) -> tuple[str, str]:
        """Split keys like 'AND au:' into an operator and field; plain keys use AND"""
        match = re.match(r"^(?:(AND|OR|NOT)\s+)?(.+?):?$", key.strip())
        return (match.group(1) or 'AND', match.group(2).strip()) if match else ('AND', key)

    @staticmethod
    def _clean_search_value(value: Any) -> str:
        """Clean a row value and encode characters that would change the request URL"""
        if value is None:
            return ''
        return str(value).strip().replace('#', '%23').replace('+', '%2B')

    @staticmethod
    def _is_search_field(key: str) -> bool:
        # search_query is added to results, so it can come back when a row is searched again
        return key not in ('rowId', 'search_query') and not key.startswith('!')

    def _extract_url_params_from_append_query(self, query: str) -> Dict[str, str]:
        """Extract URL params like '&itemSubType=book-printbook&inCatalogLanguage=eng'."""
        params: Dict[str, str] = {}
        if not query:
            return params
        for match in re.finditer(r"&([A-Za-z][A-Za-z0-9_]*)=([^&\s]+)", query):
            params[match.group(1)] = match.group(2)
        return params

    def _contains_placeholders(self, query: str) -> bool:
        """Check if query contains template placeholders like ti:{}"""
        if not query:
            return False
        return '{}' in query

    def _encode_ampersands_in_field_values(self, query: str) -> str:
        if not query or not query.strip():
            return query

        pattern = re.compile(
            r"(?P<field>[A-Za-z][A-Za-z0-9]*)(?P<op>:|!=|=)\s*(?P<value>.*?)(?=(?:\s+(?:AND|OR|NOT)\s+)|\s+&\s+[A-Za-z][A-Za-z0-9]*:|&[A-Za-z][A-Za-z0-9_]*=|$)"
        )

        def repl(match: re.Match) -> str:
            field = match.group('field')
            op = match.group('op')
            value = match.group('value')
            value_encoded = value.replace('&', '%26')
            return f"{field}{op}{value_encoded}"

        return pattern.sub(repl, query)

    def _build_query_from_criteria(self, criteria: Dict[str, Any], restricted_first_fields: set) -> str:
        """Build query from criteria fields only, or return '' if they are all blank"""
        query = ''

        for key, value in criteria.items():
            if not self._is_search_field(key):
                continue
            clean_value = self._clean_search_value(value)
            if not clean_value:
                continue

            operator, field = self._parse_criteria_key(key)
            term = f'{field}:{clean_value}'
            if query:
                query = f'{query} {operator} {term}'
            elif operator == 'NOT':
                # A query can't start by excluding something
                return ''
            elif field in restricted_first_fields:
                query = f'kw:book AND {term}'
            else:
                query = term

        return query

    def _build_append_query(self, criteria: Dict[str, Any], append_query: str) -> str:
        """Fill placeholders like ti:{} and remove blank ones.

        Returns '' if every placeholder is blank. Otherwise, a query such as
        "ti:{} AND la:eng" would return the same unrelated record for each blank row.
        """
        pattern = re.compile(r"(\b[A-Za-z][A-Za-z0-9]*)(:|=)\s*\{\}")
        blank = '\0'

        field_to_value = {
            self._parse_criteria_key(key)[1]: self._clean_search_value(value).replace('"', '')
            for key, value in criteria.items()
            if self._is_search_field(key)
        }

        fields = [match.group(1) for match in pattern.finditer(append_query)]
        if fields and not any(field_to_value.get(field) for field in fields):
            return ''

        # Remove blank terms before adding values, so text in a value is never treated as an operator
        template = pattern.sub(
            lambda match: match.group(0) if field_to_value.get(match.group(1)) else blank, append_query
        )
        previous = None
        while previous != template:
            previous = template
            template = re.sub(rf"\(\s*{blank}\s*\)", blank, template)
            template = re.sub(rf"\s+(?:(?:AND|OR)\s+)?NOT\s+{blank}", "", template)
            template = re.sub(rf"\s+(?:AND|OR)\s+{blank}", "", template)
            template = re.sub(rf"{blank}\s+(?:AND|OR)\s+", "", template)

        template = template.strip()
        if blank in template or re.match(r"\(*\s*NOT\s", template):
            # What's left can't be searched safely
            return ''

        return pattern.sub(
            lambda match: f"{match.group(1)}{match.group(2)}{field_to_value[match.group(1)]}", template
        )

    def _parse_search_response(self, response_data: Dict[str, Any], original_criteria: Dict[str, Any], isRefining: bool) -> Dict[str, Any]:
        """Parse OCLC API response and extract only the requested fields, maintaining order"""
        try:
            result = {}

            # Always include OCLC number FIRST
            if "briefRecords" in response_data and response_data["briefRecords"]:
                record = response_data['briefRecords'][0]
                result['oclc_number'] = record.get('oclcNumber', '')
            else:
                result['oclc_number'] = ''

            # Add rowId after oclc_number if it exists
            if 'rowId' in original_criteria:
                result['rowId'] = original_criteria['rowId']

            # Define field mappings (base_field -> api_field)
            field_mappings = {
                'ti': 'title',
                'au': 'creator',
                'la': 'language',
                'pb': 'publisher',
                'pl': 'publicationPlace',
                'yr': 'machineReadableDate',
                'bn': 'isbns',
                'pn': 'contributor',
                'in': 'issns'
            }
            
            new_field_mappings = {
                'title': 'ti_new',
                'creator': 'au_new',
                'language': 'la_new',
                'publisher': 'pb_new',
                'publicationPlace': 'pl_new',
                'machineReadableDate': 'yr_new',
                'isbns': 'bn_new',
                'issns': 'in_new'
            }

            # Process fields in the order they appear in original criteria (excluding ! fields)
            if "briefRecords" in response_data and response_data["briefRecords"]:
                record = response_data['briefRecords'][0]
                for field_key in original_criteria.keys():
                    if field_key == 'rowId' or field_key.startswith('!'):
                        continue

                    # Add original field from criteria
                    result[field_key] = original_criteria[field_key]

                    # Extract base field name for mapping
                    base_field = field_key
                    if field_key.startswith(('AND ', 'OR ', 'NOT ')):
                        # Extract field name after operator
                        parts = field_key.split(' ', 1)
                        if len(parts) > 1:
                            base_field = parts[1].rstrip(':')
                    else:
                        base_field = field_key.rstrip(':')

                    # Add corresponding new field from API response if mapping exists
                    if base_field in field_mappings:
                        api_field = field_mappings[base_field]
                        new_field = f'{base_field}_new'

                        if api_field in record:
                            if api_field in ['isbns', 'issns'] and record[api_field]:
                                # Handle ISBNs/ISSNs - convert list to comma-separated string
                                result[new_field] = ','.join(record[api_field])
                            else:
                                result[new_field] = record.get(api_field, '')
                        else:
                            result[new_field] = ''

                # Map of OCLC API field names to their _new field names
                all_oclc_fields = {
                    'title': 'title_new',
                    'creator': 'creator_new',
                    'publisher': 'publisher_new',
                    'publicationPlace': 'publicationPlace_new',
                    'date': 'date_new',
                    'language': 'language_new',
                    'isbns': 'isbns_new',
                    'issns': 'issns_new',
                    'mergedOclcNumbers': 'mergedOclcNumbers_new',
                    'generalFormat': 'generalFormat_new',
                    'specificFormat': 'specificFormat_new',
                    'edition': 'edition_new',
                    'machineReadableDate': 'machineReadableDate_new',
                    'publicationDate': 'publicationDate_new'
                }

                # Add all available OCLC fields that aren't already included
                for oclc_field, new_field_name in all_oclc_fields.items():
                    if new_field_name not in result and oclc_field in record and result.get(new_field_mappings.get(oclc_field)) is None:
                        if oclc_field in ['isbns', 'issns', 'mergedOclcNumbers'] and record[oclc_field]:
                            # Handle array fields - convert to comma-separated string
                            result[new_field_name] = ','.join(record[oclc_field])
                        else:
                            result[new_field_name] = record.get(oclc_field, '')

                # Flatten any additional fields (including nested ones like catalogingInfo.*)
                flattened_field_mappings = {
                    'title_new': 'ti_new',
                    'creator_new': 'au_new',
                    'language_new': 'la_new',
                    'publisher_new': 'pb_new',
                    'publicationPlace_new': 'pl_new',
                    'date_new': 'yr_new',
                    'isbns_new': 'bn_new',
                    'issns_new': 'in_new'
                }
                
                flattened = self._flatten_brief_record(record)
                for flat_key, flat_value in flattened.items():
                    # Avoid overwriting fields already set above and skip original criteria keys
                    if flat_key not in result and flat_key not in original_criteria and result.get(flattened_field_mappings.get(flat_key)) is None:
                        result[flat_key] = flat_value

            # Add all fields that start with ! LAST
            for field in original_criteria:
                if field.startswith('!'):
                    result[field] = original_criteria[field]

            return result

        except Exception as e:
            logging.error(f"[{self._correlation_id}] Error parsing search response: {str(e)}")
            return self._build_error_response(original_criteria, f"Error parsing response: {str(e)}", isRefining)

    def _build_error_response(self, original_criteria: Dict[str, Any], error_message: str, isRefining: bool = False) -> Dict[str, Any]:
        """Build error response maintaining the same field order as successful responses"""
        result = {}

        # Always include OCLC number FIRST
        result['oclc_number'] = ""

        # Add rowId after oclc_number if it exists
        if 'rowId' in original_criteria:
            result['rowId'] = original_criteria['rowId']

        # Define field mappings (base_field -> api_field) to mirror _parse_search_response behavior
        field_mappings = {
            'ti': 'title',
            'au': 'creator',
            'la': 'language',
            'pb': 'publisher',
            'pl': 'publicationPlace',
            'yr': 'machineReadableDate',
            'bn': 'isbns',
            'pn': 'contributor',
            'in': 'issns'
        }

        # Add original search fields in order (excluding ! fields)
        for field_key in original_criteria.keys():
            if field_key == 'rowId' or field_key.startswith('!'):
                continue

            # Add original field from criteria
            result[field_key] = original_criteria[field_key]

            # Extract base field name for mapping
            base_field = field_key
            if field_key.startswith(('AND ', 'OR ', 'NOT ')):
                # Extract field name after operator
                parts = field_key.split(' ', 1)
                if len(parts) > 1:
                    base_field = parts[1].rstrip(':')
            else:
                base_field = field_key.rstrip(':')

            # Add empty _new field ONLY for fields that have mappings, matching _parse_search_response behavior
            if base_field in field_mappings:
                result[f'{base_field}_new'] = ""

        # Add error field
        result['error'] = error_message

        # Add all fields that start with ! LAST
        for field in original_criteria:
            if field.startswith('!'):
                result[field] = original_criteria[field]

        return result
    
    def _flatten_brief_record(self, data: Any, prefix: str = "", accumulator: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Flatten a brief record dict into flat keys with `_new` suffix.

        - Nested objects are flattened using `<parent>_<child>` names (camelCase preserved)
        - Lists are converted into comma separated values
        - `oclcNumber` is skipped (already exposed as `oclc_number`)
        """
        if accumulator is None:
            accumulator = {}

        if isinstance(data, dict):
            for key, value in data.items():
                if key == 'oclcNumber':
                    continue
                child_prefix = f"{prefix}{key}" if not prefix else f"{prefix}_{key}"
                self._flatten_brief_record(value, child_prefix, accumulator)
        elif isinstance(data, list):
            flat_key = f"{prefix}_new" if not prefix.endswith("_new") else prefix
            try:
                accumulator[flat_key] = ','.join(str(item) for item in data)
            except Exception:
                accumulator[flat_key] = ''
        else:
            flat_key = f"{prefix}_new" if not prefix.endswith("_new") else prefix
            accumulator[flat_key] = '' if data is None else data

        return accumulator

    async def generate_xml(self, oclc_numbers: List[str], format_type: str = "marcxml") -> str:
        """Generate XML for given OCLC numbers with specified format

        Args:
            oclc_numbers: List of OCLC numbers to fetch
            format_type: Either 'marcxml' for MARCXML format or 'marc' for raw MARC format
        """

        access_token = self.token_manager.get_shared_token()

        # Set appropriate Accept header based on format type
        if format_type == "marcxml":
            accept_header = 'application/marcxml+xml'
        else:  # marc format
            accept_header = 'application/marc'

        headers = {
            'Authorization': f'Bearer {access_token}',
            'Accept': accept_header
        }

        async def fetch_one(oclc_number: str) -> Optional[str]:
            try:
                async with self._sem:
                    response = await asyncio.to_thread(
                        requests.get,
                        f"{OCLC_API_BASE_URL}/manage/bibs/{oclc_number}",
                        headers=headers,
                        timeout=30
                    )
                response.raise_for_status()
                if int(response.headers.get('x-ratelimit-remaining-day', '1')) == 0:
                    logging.warning(f"[{self._correlation_id}] Rate limit may be exceeded soon - remaining day is 0")
                return response.text
            except Exception as e:
                logging.error(f"[{self._correlation_id}] Error fetching data for OCLC number {oclc_number}: {str(e)}")
                return None

        xml_records = [r for r in await asyncio.gather(*[fetch_one(n) for n in oclc_numbers]) if r]

        return self._combine_xml(xml_records, format_type)

    def _combine_xml(self, xml_records: List[str], format_type: str) -> str:
        """Combine multiple records into single document based on format type"""
        if not xml_records:
            if format_type == "marcxml":
                return '<?xml version="1.0" encoding="UTF-8"?>\n<collection xmlns="http://www.loc.gov/MARC21/slim">\n</collection>'
            else:  # marc format
                return ''  # Empty MARC file

        if format_type == "marcxml":
            # Handle MARCXML format
            combined = '<?xml version="1.0" encoding="UTF-8"?>\n'
            combined += '<collection xmlns="http://www.loc.gov/MARC21/slim">\n'

            for xml_record in xml_records:
                try:
                    start = xml_record.find('<record')
                    end = xml_record.find('</record>') + 9
                    if start != -1 and end != -1:
                        combined += '  ' + xml_record[start:end] + '\n'
                except Exception as e:
                    logging.warning(f"[{self._correlation_id}] Error processing MARCXML record: {str(e)}")
                    continue

            combined += '</collection>'
        else:  # marc format
            # Handle raw MARC format - just concatenate the records
            combined = ''
            for marc_record in xml_records:
                try:
                    # Raw MARC data is usually binary/text, just concatenate
                    combined += marc_record + '\n'
                except Exception as e:
                    logging.warning(f"[{self._correlation_id}] Error processing MARC record: {str(e)}")
                    continue

        return combined

    def _combine_marc_xml(self, xml_records: List[str]) -> str:
        """Combine multiple MARCXML records into single document (legacy method)"""
        # Keep this method for backward compatibility, but redirect to new method
        return self._combine_xml(xml_records, "marcxml")
