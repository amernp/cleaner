import pandas as pd
import numpy as np
import os
from datetime import datetime
import glob
import reportlab
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch

# ==============================================================================
# SCRIPT CONFIGURATION
# ==============================================================================
INPUT_DATA_DIR = "input_data"
OUTPUT_DIR_PREFIX = "Output"

COLUMNS_TO_KEEP = ['ACCOUNT_NO', 'FIRST_NAME', 'MIDDLE_NAME', 'LAST_NAME',
                   'STB', 'VC', 'PLAN_NAME', 'ENDDATE', 'PACK_TYPE', 'STATUS']

STATUS_SORT_ORDER = {'ACTIVE': 0, 'DEACTIVATED': 1, 'DISCONNECT': 2}
# ==============================================================================

def clean_single_file(file_path):
    area_name = os.path.basename(file_path).split('.')[0].upper()
    print(f"Processing data for Area: {area_name} from '{file_path}'...")
    
    try:
        df = pd.read_csv(file_path)
    except FileNotFoundError:
        print(f"Error: The file '{file_path}' was not found. Skipping.")
        return None, None
    except Exception as e:
        print(f"An error occurred while reading '{file_path}': {e}. Skipping.")
        return None, None

    rows_before = len(df)
    cleaning_stats = {
        'area': area_name,
        'rows_before': rows_before,
        'rows_removed_plan': 0,
        'rows_removed_pack': 0,
        'rows_removed_duplicates': 0,
        'rows_after': 0
    }
    
    try:
        df_cleaned = df[COLUMNS_TO_KEEP].copy()
    except KeyError as e:
        print(f"Error: Mismatched column names for '{file_path}'. Please check COLUMNS_TO_KEEP.")
        print(f"Missing columns: {e}")
        print("Available columns are:", df.columns.tolist())
        return None, None

    for col in ['FIRST_NAME', 'MIDDLE_NAME', 'LAST_NAME']:
        if col in df_cleaned.columns:
            df_cleaned[col] = df_cleaned[col].replace('null', '').fillna('')
    
    df_cleaned['FULL_NAME'] = df_cleaned['FIRST_NAME'].astype(str) + ' ' + \
                             df_cleaned['MIDDLE_NAME'].astype(str) + ' ' + \
                             df_cleaned['LAST_NAME'].astype(str)
    df_cleaned['FULL_NAME'] = df_cleaned['FULL_NAME'].str.strip().str.replace('  ', ' ')
    df_cleaned = df_cleaned.drop(columns=['FIRST_NAME', 'MIDDLE_NAME', 'LAST_NAME'])
    df_cleaned['AREA'] = area_name
    
    df_cleaned['STB'] = df_cleaned['STB'].astype(str).str.lstrip("'")
    df_cleaned['VC'] = df_cleaned['VC'].replace('null', np.nan)
    df_cleaned['VC'] = df_cleaned['VC'].fillna(df_cleaned['STB'])

    # Remove decimals from VC numbers
    df_cleaned['VC'] = df_cleaned['VC'].apply(lambda x: str(x).split('.')[0] if pd.notnull(x) else '')

    rows_before_plan_filter = len(df_cleaned)
    df_cleaned = df_cleaned[df_cleaned['PLAN_NAME'] != "HW MH FTA ALC ADD ON 30d"]
    cleaning_stats['rows_removed_plan'] = rows_before_plan_filter - len(df_cleaned)
    
    rows_before_pack_filter = len(df_cleaned)
    df_cleaned = df_cleaned[df_cleaned['PACK_TYPE'] != "ALA"]
    cleaning_stats['rows_removed_pack'] = rows_before_pack_filter - len(df_cleaned)

    df_cleaned['ENDDATE'] = pd.to_datetime(df_cleaned['ENDDATE'], format='%d-%m-%y', errors='coerce')
    df_cleaned['ENDDATE'] = df_cleaned['ENDDATE'] - pd.Timedelta(days=1)
    df_cleaned['STATUS_SORT'] = df_cleaned['STATUS'].map(STATUS_SORT_ORDER).fillna(3)
    
    df_sorted = df_cleaned.sort_values(by=['VC', 'STATUS_SORT', 'ENDDATE'], ascending=[True, True, False])
    rows_before_duplicates = len(df_sorted)
    df_final_cleaned = df_sorted.drop_duplicates(subset='VC', keep='first')
    cleaning_stats['rows_removed_duplicates'] = rows_before_duplicates - len(df_final_cleaned)
    df_final_cleaned = df_final_cleaned.drop(columns=['STATUS_SORT'])
    
    cleaning_stats['rows_after'] = len(df_final_cleaned)
    return df_final_cleaned, cleaning_stats


def generate_pdf_reports(output_dir, master_df, report_type, data_subset=None):
    pdf_dir = os.path.join(output_dir, f"{report_type.upper()}_PDF")
    os.makedirs(pdf_dir, exist_ok=True)
    
    styles = getSampleStyleSheet()
    header_style = styles['h1']
    header_style.alignment = 1
    
    df_to_process = master_df if data_subset is None else data_subset

    margin = 0.5 * inch
    page_width, page_height = landscape(A4)
    
    def create_pdf_from_df(df_input, title_text, file_path):
        pdf_df = df_input.copy()
        pdf_df = pdf_df.drop(columns=['ACCOUNT_NO', 'STB', 'PACK_TYPE'], errors='ignore')
        pdf_df['ENDDATE'] = pdf_df['ENDDATE'].dt.strftime('%d-%b-%Y')

        # === Add Sr. No. column ===
        pdf_df.insert(0, "Sr. No.", range(1, len(pdf_df) + 1))

        # === Auto-adjust column widths ===
        col_lengths = {}
        for col in pdf_df.columns:
            max_len = pdf_df[col].astype(str).map(len).max()
            header_len = len(str(col))
            col_lengths[col] = max(max_len, header_len)

        total_len = sum(col_lengths.values())
        available_width = page_width - (2 * margin)
        col_widths = [(col_lengths[col] / total_len) * available_width for col in pdf_df.columns]

        data = [pdf_df.columns.tolist()] + pdf_df.values.tolist()
        doc = SimpleDocTemplate(file_path, pagesize=landscape(A4),
                                leftMargin=margin, rightMargin=margin,
                                topMargin=margin, bottomMargin=margin)
        
        table_style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.white),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
            ('BOX', (0, 0), (-1, -1), 1, colors.black),
            ('VALIGN', (0,0), (-1, -1), 'MIDDLE'),
        ])
        
        table = Table(data, colWidths=col_widths)
        table.setStyle(table_style)
        
        elements = [
            Paragraph(title_text, header_style),
            Spacer(1, 0.2*inch),
            table
        ]
        doc.build(elements)
        
    if report_type == "master":
        create_pdf_from_df(df_to_process, "Master Combined Data Report",
                           os.path.join(pdf_dir, "master_combined_data.pdf"))

    elif report_type == "areawise":
        for area, df_area in df_to_process.groupby('AREA'):
            create_pdf_from_df(df_area, f"Customer Report for Area: {area}",
                               os.path.join(pdf_dir, f"{area}_report.pdf"))

    elif report_type == "packwise":
        for plan, df_plan in df_to_process.groupby('PLAN_NAME'):
            clean_plan_name = "".join(c for c in plan if c.isalnum() or c == ' ').strip()
            clean_plan_name = "_".join(clean_plan_name.split())
            create_pdf_from_df(df_plan, f"Customers with Plan: {plan}",
                               os.path.join(pdf_dir, f"{clean_plan_name}_report.pdf"))

    elif report_type == "statuswise":
        for status, df_status in df_to_process.groupby('STATUS'):
            create_pdf_from_df(df_status, f"Customers with Status: {status.upper()}",
                               os.path.join(pdf_dir, f"{status.upper()}_report.pdf"))


def generate_summary_report(output_dir, all_stats):
    report_path = os.path.join(output_dir, "summary_report.txt")
    with open(report_path, "w") as f:
        f.write(f"Data Cleaning Summary Report - {datetime.now().strftime('%d-%m-%Y %H:%M')}\n")
        f.write("=" * 50 + "\n\n")

        total_rows_processed = total_rows_after = total_removed_plan = 0
        total_removed_pack = total_removed_duplicates = 0

        for stats in all_stats:
            f.write(f"--- Area: {stats['area']} ---\n")
            f.write(f"  Rows before cleaning: {stats['rows_before']}\n")
            f.write(f"  Rows removed (Plan Filter): {stats['rows_removed_plan']}\n")
            f.write(f"  Rows removed (Pack Type Filter): {stats['rows_removed_pack']}\n")
            f.write(f"  Rows removed (Duplicates): {stats['rows_removed_duplicates']}\n")
            f.write(f"  Final rows after cleaning: {stats['rows_after']}\n\n")

            total_rows_processed += stats['rows_before']
            total_rows_after += stats['rows_after']
            total_removed_plan += stats['rows_removed_plan']
            total_removed_pack += stats['rows_removed_pack']
            total_removed_duplicates += stats['rows_removed_duplicates']

        f.write("--- Overall Summary ---\n")
        f.write(f"Total rows processed: {total_rows_processed}\n")
        f.write(f"Total rows removed by Plan filter: {total_removed_plan}\n")
        f.write(f"Total rows removed by Pack Type filter: {total_removed_pack}\n")
        f.write(f"Total rows removed by Duplicate handling: {total_removed_duplicates}\n")
        f.write(f"Total final rows: {total_rows_after}\n")


def generate_insights_report(output_dir, master_df):
    insights_path = os.path.join(output_dir, "data_insights.xlsx")
    with pd.ExcelWriter(insights_path) as writer:
        area_counts = master_df['AREA'].value_counts().reset_index()
        area_counts.columns = ['Area', 'Customer Count']
        area_counts.to_excel(writer, sheet_name='Customers_by_Area', index=False)
        
        status_counts = master_df['STATUS'].value_counts().reset_index()
        status_counts.columns = ['Status', 'Customer Count']
        status_counts.to_excel(writer, sheet_name='Customers_by_Status', index=False)
        
        top_plans = master_df['PLAN_NAME'].value_counts().head(10).reset_index()
        top_plans.columns = ['Plan Name', 'Customer Count']
        top_plans.to_excel(writer, sheet_name='Top_10_Plans', index=False)

        area_pack_summary = master_df.groupby(['AREA', 'PLAN_NAME']).size().reset_index(name='Customer Count')
        area_pack_summary.sort_values(by=['AREA', 'Customer Count'], ascending=[True, False], inplace=True)
        area_pack_summary.to_excel(writer, sheet_name='Area_Pack_Summary', index=False)


def main():
    today_date = datetime.now().strftime("%d%m%y")
    output_dir = os.path.join(os.getcwd(), f"{OUTPUT_DIR_PREFIX}_{today_date}")
    os.makedirs(output_dir, exist_ok=True)
    
    if not os.path.exists(INPUT_DATA_DIR):
        os.makedirs(INPUT_DATA_DIR)
        print(f"Created input data directory: '{INPUT_DATA_DIR}'. Please place your CSV files here.")
        return

    csv_files = glob.glob(os.path.join(INPUT_DATA_DIR, "*.csv"))
    if not csv_files:
        print(f"No CSV files found in '{INPUT_DATA_DIR}'. Please add your files and run again.")
        return

    all_cleaned_dfs, all_stats = [], []
    for file_path in csv_files:
        cleaned_df, stats = clean_single_file(file_path)
        if cleaned_df is not None:
            all_cleaned_dfs.append(cleaned_df)
            all_stats.append(stats)

    if not all_cleaned_dfs:
        print("No data was successfully cleaned. Exiting.")
        return

    master_df = pd.concat(all_cleaned_dfs, ignore_index=True)
    master_df['STATUS_SORT'] = master_df['STATUS'].map(STATUS_SORT_ORDER).fillna(3)
    master_df = master_df.sort_values(by='STATUS_SORT', ascending=True)
    master_df = master_df.drop(columns=['STATUS_SORT'])
    
    final_master_df = master_df.drop(columns=['STB', 'PACK_TYPE'], errors='ignore')
    
    generate_summary_report(output_dir, all_stats)
    generate_insights_report(output_dir, final_master_df)
    
    master_file_path = os.path.join(output_dir, "master_combined_data.xlsx")
    final_master_df.to_excel(master_file_path, index=False)
    generate_pdf_reports(output_dir, master_df, "master")

    areawise_dir = os.path.join(output_dir, "AREAWISE_DATA")
    os.makedirs(areawise_dir, exist_ok=True)
    for area, df_area in master_df.groupby('AREA'):
        area_file_path = os.path.join(areawise_dir, f"{area}_data.xlsx")
        df_area.drop(columns=['STB', 'PACK_TYPE'], errors='ignore').to_excel(area_file_path, index=False)
    generate_pdf_reports(output_dir, master_df, "areawise")
        
    packwise_dir = os.path.join(output_dir, "PACKWISE_DATA")
    os.makedirs(packwise_dir, exist_ok=True)
    for plan, df_plan in final_master_df.groupby('PLAN_NAME'):
        clean_plan_name = "".join(c for c in plan if c.isalnum() or c == ' ').strip()
        clean_plan_name = "_".join(clean_plan_name.split())
        plan_file_path = os.path.join(packwise_dir, f"{clean_plan_name}.xlsx")
        df_plan.to_excel(plan_file_path, index=False)
    generate_pdf_reports(output_dir, final_master_df, "packwise")

    statuswise_dir = os.path.join(output_dir, "STATUSWISE_DATA")
    os.makedirs(statuswise_dir, exist_ok=True)
    for status, df_status in final_master_df.groupby('STATUS'):
        status_file_path = os.path.join(statuswise_dir, f"{status.upper()}_data.xlsx")
        df_status.to_excel(status_file_path, index=False)
    generate_pdf_reports(output_dir, final_master_df, "statuswise")


if __name__ == "__main__":
    main()
