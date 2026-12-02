// Columns that hold app data rather than search values
const isSearchColumn = (column: string) =>
	Boolean(column) &&
	column !== 'select' &&
	column !== 'id' &&
	column !== 'rowId' &&
	column !== 'error' &&
	column !== 'oclc_number' &&
	column !== 'search_query' &&
	!column.endsWith('_new') &&
	!column.startsWith('!')

// The search values sent to the server. Searches and previews both use this.
export const toSearchCriteria = (row: Record<string, unknown>) =>
	Object.fromEntries(
		Object.keys(row)
			.filter(isSearchColumn)
			.map((column) => [column, row[column]]),
	)
