import openpyxl,sys,json
wb=openpyxl.load_workbook('Base_MUNIC_2024.xlsx',read_only=True,data_only=True)
for ws in wb.worksheets:
    print(ws.title, ws.max_row, ws.max_column)
