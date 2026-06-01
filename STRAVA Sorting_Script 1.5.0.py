"""
STRAVA EXPORT ORGANIZER
=======================
Description: Crawls Strava's export structure to organize activities into 
             dated folders, extracts descriptions, copies mapped media, 
             and renders GPX/FIT/TCX tracks onto OpenStreetMap with geolocation.

REVISION HISTORY:
-----------------------------------------------------------------------------
v1.5.0 | 2026-06-01 | Gemini | Automated .ico generation using Pillow and 
                               desktop.ini configuration for windows explorer.
-----------------------------------------------------------------------------
"""

import os
import re
import sys
import shutil
import gzip
import subprocess
from datetime import datetime
import pandas as pd
import gpxpy
from staticmap import StaticMap, Line

# Attempt to load Image processing for ICO creation
try:
    from PIL import Image
except ImportError:
    Image = None

# Attempt to load reverse geocoding library cleanly
try:
    import reverse_geocoder as rg
except ImportError:
    rg = None

# Attempt to load fitparse library cleanly
try:
    from fitparse import FitFile
except ImportError:
    FitFile = None

# --- CONFIGURATION ---
ACTIVITIES_CSV = "activities.csv"
OUTPUT_DIR = "Strava_Organized"
HISTORY_FILE = "sorting_history.txt"

FRENCH_MONTHS = {
    'janv.': '01', 'janvier': '01', 'févr.': '02', 'février': '02', 'mars': '03',
    'avr.': '04', 'avril': '04', 'mai': '05', 'juin': '06', 'juil.': '07', 
    'juillet': '07', 'août': '08', 'sept.': '09', 'septembre': '09',
    'oct.': '10', 'octobre': '10', 'nov.': '11', 'novembre': '11', 'déc.': '12', 'décembre': '12'
}

def parse_french_date(date_str):
    """Parses '3 avr. 2026, 08:35:51' into '2026-04-03'"""
    try:
        date_str = str(date_str).strip('"').strip()
        match = re.match(r'(\d+)\s+([^\s,]+)\s+(\d{4})', date_str)
        if match:
            day = int(match.group(1))
            month_str = match.group(2).lower()
            year = int(match.group(3))
            month = FRENCH_MONTHS.get(month_str, '01')
            return f"{year}-{int(month):02d}-{day:02d}"
    except Exception:
        pass
    return None

def clean_folder_name(name):
    """Removes invalid characters and windows-illegal trailing periods/spaces."""
    cleaned = re.sub(r'[\\/*?:"<>|]', "", str(name)).strip()
    return cleaned.rstrip('.').strip()

def get_location_from_coords(lat, lon):
    """Returns City/Location Name using offline reverse geocoding."""
    if rg is not None and lat and lon:
        try:
            result = rg.search((lat, lon), verbose=False)
            if result:
                return result[0].get('name', '')
        except Exception:
            pass
    return ""

def parse_gpx_coordinates(gpx_path):
    """Parses GPX/GPX.GZ track data coordinates."""
    try:
        if gpx_path.endswith('.gz'):
            with gzip.open(gpx_path, 'rt', encoding='utf-8') as f:
                gpx = gpxpy.parse(f)
        else:
            with open(gpx_path, 'r', encoding='utf-8') as f:
                gpx = gpxpy.parse(f)
                
        coordinates = []
        for track in gpx.tracks:
            for segment in track.segments:
                for point in segment.points:
                    coordinates.append([point.longitude, point.latitude])
        return coordinates
    except Exception:
        return []

def parse_tcx_coordinates(tcx_path):
    """Parses TCX/TCX.GZ track data coordinates using clean regex to bypass namespace limits."""
    coordinates = []
    try:
        if tcx_path.endswith('.gz'):
            with gzip.open(tcx_path, 'rt', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        else:
            with open(tcx_path, 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
        
        lats = re.findall(r'<LatitudeDegrees>([\d\.-]+)</LatitudeDegrees>', content)
        lons = re.findall(r'<LongitudeDegrees>([\d\.-]+)</LongitudeDegrees>', content)
        
        for lat, lon in zip(lats, lons):
            coordinates.append([float(lon), float(lat)])
    except Exception:
        pass
    return coordinates

def parse_fit_coordinates(fit_path):
    """Parses .fit/.fit.gz track data with safe auto-scaling for coordinates."""
    coordinates = []
    if FitFile is None:
        return coordinates
    try:
        if fit_path.endswith('.gz'):
            with gzip.open(fit_path, 'rb') as f:
                fitfile = FitFile(f.read())
        else:
            fitfile = FitFile(fit_path)
            
        for record in fitfile.get_messages('record'):
            lat = record.get_value('position_lat')
            lon = record.get_value('position_long')
            if lat is not None and lon is not None:
                if abs(lat) > 90 or abs(lon) > 180:
                    lat = lat * (180 / 2**31)
                    lon = lon * (180 / 2**31)
                coordinates.append([lon, lat])
    except Exception:
        pass
    return coordinates

def load_history():
    """Loads previously processed signatures to allow incremental additions."""
    history = set()
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            for line in f:
                match = re.match(r"^\[.*?\]\s+(.+)$", line.strip())
                if match:
                    history.add(match.group(1).strip())
    return history

def log_to_history(signature):
    """Appends completed activity signature with execution date."""
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{current_time}] {signature}\n")

def main():
    print("[SYSTEM] Launching Strava Organizer Script v1.5.0...")
    
    if not os.path.exists(ACTIVITIES_CSV):
        print(f"[ERROR] Required base file '{ACTIVITIES_CSV}' not found.")
        return

    # Diagnostic warnings
    if Image is None:
        print("[WARNING] 'Pillow' module not installed! ('pip install Pillow'). Icon customization features are locked.")
    if rg is None:
        print("[NOTICE] 'reverse_geocoder' module not installed. Running without location naming tags.")
    if FitFile is None:
        print("[WARNING] 'fitparse' module not installed! .fit and .fit.gz files cannot be read.")

    df = pd.read_csv(ACTIVITIES_CSV)
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    processed_history = load_history()
    
    # Pre-filtering phase to identify only new tasks
    queue = []
    for idx, row in df.iterrows():
        raw_date = row.get("Date de l'activité")
        if pd.isna(raw_date):
            continue
            
        date_iso = parse_french_date(raw_date)
        if not date_iso:
            continue
            
        act_name = clean_folder_name(row.get("Nom de l'activité", "Activité sans nom"))
        file_relative_path = str(row.get("Nom du fichier")).strip() if pd.notna(row.get("Nom du fichier")) else ""
        
        signature = f"{date_iso}_{act_name}_{file_relative_path}"
        
        if signature in processed_history:
            continue
            
        queue.append({
            'row': row,
            'date_iso': date_iso,
            'raw_date': raw_date,
            'act_name': act_name,
            'file_path': file_relative_path,
            'signature': signature
        })

    total_items = len(queue)
    if total_items == 0:
        print("\n[SUCCESS] Tout est déjà à jour ! Aucun nouvel élément à traiter.")
        return

    print(f"[SYSTEM] Base chargée. {total_items} nouveaux éléments détectés à trier.")
    print("[SYSTEM] Démarrage du traitement. Appuyez sur Ctrl+C pour stopper proprement.\n")
    
    current_count = 0
    
    try:
        for item in queue:
            current_count += 1
            progress_pct = (current_count / total_items) * 100
            
            row = item['row']
            date_iso = item['date_iso']
            raw_date = item['raw_date']
            act_name = item['act_name']
            file_relative_path = item['file_path']
            media_paths_raw = row.get("Support")
            
            coords = []
            location_prefix = ""
            gps_status_text = "Aucun fichier de trace trouvé (activité manuelle ou en intérieur)."
            city_name = ""
            
            # Read files to acquire primary track data points based on extension
            if file_relative_path:
                src_file_path = os.path.normpath(file_relative_path)
                if os.path.exists(src_file_path):
                    if src_file_path.endswith(('.gpx', '.gpx.gz')):
                        coords = parse_gpx_coordinates(src_file_path)
                        gps_status_text = f"Trace GPX lue ({len(coords)} points)." if coords else "Fichier GPX vide de coordonnées."
                    elif src_file_path.endswith(('.tcx', '.tcx.gz')):
                        coords = parse_tcx_coordinates(src_file_path)
                        gps_status_text = f"Trace TCX lue ({len(coords)} points)." if coords else "Fichier TCX vide de coordonnées."
                    elif src_file_path.endswith(('.fit', '.fit.gz')):
                        if FitFile is not None:
                            coords = parse_fit_coordinates(src_file_path)
                            gps_status_text = f"Trace FIT lue ({len(coords)} points)." if coords else "Fichier FIT vide de coordonnées."
                        else:
                            gps_status_text = "Fichier FIT détecté mais illisible : le module 'fitparse' est manquant."
                else:
                    gps_status_text = f"Fichier de trace référencé introuvable sur le disque : {src_file_path}"
            
            # Resolve geocoded metadata strings
            if coords and rg:
                first_lon, first_lat = coords[0]
                city_name = get_location_from_coords(first_lat, first_lon)
                if city_name:
                    location_prefix = f"{clean_folder_name(city_name)} - "
            
            # Format folder layout safely
            folder_name = f"{date_iso} - {location_prefix}{act_name}"
            activity_folder = os.path.join(OUTPUT_DIR, folder_name)
            os.makedirs(activity_folder, exist_ok=True)
            
            print(f"[{progress_pct:.0f}%] {current_count}/{total_items} -> Processing: {folder_name}")
            
            # Output comprehensive description file
            desc_file_path = os.path.join(activity_folder, "description.txt")
            with open(desc_file_path, "w", encoding="utf-8") as f:
                f.write(f"Nom : {act_name}\n")
                f.write(f"Date : {raw_date} ({date_iso})\n")
                f.write(f"Type : {row.get('Type d\'activité', 'Inconnu')}\n")
                f.write(f"Distance : {row.get('Distance', 'N/A')} km\n")
                f.write(f"Statut GPS : {gps_status_text}\n")
                if coords:
                    f.write(f"Coordonnées de départ : Lat {coords[0][1]}, Lon {coords[0][0]}\n")
                    f.write(f"Localisation détectée : {city_name if city_name else 'Inconnue (Hors-Zone)'}\n")
                f.write(f"Description :\n{row.get('Description de l\'activité', '') if pd.notna(row.get('Description de l\'activité')) else ''}\n")

            # Plot lines and output target maps
            if coords:
                map_output_path = os.path.join(activity_folder, "view_route.png")
                try:
                    m = StaticMap(800, 600, url_template="https://tile.openstreetmap.org/{z}/{x}/{y}.png")
                    m.add_line(Line(coords, '#FF5722', 4))
                    m.render().save(map_output_path)
                except Exception as e:
                    print(f"    * Map engine rendering fault: {e}")

            # Handle media assets relocation with custom sequencing rules
            if pd.notna(media_paths_raw):
                media_files = [p.strip() for p in str(media_paths_raw).split('|') if p.strip()]
                date_reversed = date_iso.replace("-", "")
                
                for media_idx, media_relative_path in enumerate(media_files, start=1):
                    src_media_path = os.path.normpath(media_relative_path)
                    if os.path.exists(src_media_path):
                        _, ext = os.path.splitext(src_media_path)
                        
                        new_media_name = f"{date_reversed} - {act_name} - {media_idx:03d}{ext.lower()}"
                        dest_photo_path = os.path.join(activity_folder, new_media_name)
                        
                        if not os.path.exists(dest_photo_path):
                            shutil.copy2(src_media_path, dest_photo_path)
                        
                        # Asset generation phase for directory covers (First Image)
                        if media_idx == 1:
                            folder_jpg_path = os.path.join(activity_folder, "folder.jpg")
                            icon_ico_path = os.path.join(activity_folder, "icon.ico")
                            ini_path = os.path.join(activity_folder, "desktop.ini")
                            
                            # Standard folder.jpg
                            if not os.path.exists(folder_jpg_path):
                                shutil.copy2(src_media_path, folder_jpg_path)
                            
                            # v1.5.0: Native ICO compilation & Windows layout registration
                            if Image is not None and not os.path.exists(icon_ico_path):
                                try:
                                    img = Image.open(src_media_path)
                                    # Crop to perfect square to prevent distortion
                                    width, height = img.size
                                    min_dim = min(width, height)
                                    left = (width - min_dim) / 2
                                    top = (height - min_dim) / 2
                                    img_square = img.crop((left, top, left + min_dim, top + min_dim))
                                    
                                    # Save optimized square format to ICO payload
                                    img_square.save(icon_ico_path, format='ICO', sizes=[(256, 256), (128, 128), (64, 64), (32, 32)])
                                except Exception as e:
                                    print(f"    * Image to ICO converter issue: {e}")

                            # Write Windows UI instruction layout
                            if os.path.exists(icon_ico_path) and not os.path.exists(ini_path):
                                try:
                                    with open(ini_path, "w", encoding="cp1252") as ini:
                                        ini.write("[.ShellClassInfo]\r\n")
                                        ini.write("IconResource=icon.ico,0\r\n")
                                        ini.write("[ViewState]\r\n")
                                        ini.write("FolderType=Generic\r\n")
                                    
                                    # Crucial step: Directories require Read-Only or System state flags 
                                    # for Windows Explorer to read their desktop.ini payload.
                                    subprocess.run(f'attrib +r "{activity_folder}"', shell=True, stdout=subprocess.DEVNULL)
                                    
                                    # Mask metadata assets from human sight
                                    subprocess.run(f'attrib +h +s "{ini_path}"', shell=True, stdout=subprocess.DEVNULL)
                                    subprocess.run(f'attrib +h "{icon_ico_path}"', shell=True, stdout=subprocess.DEVNULL)
                                    subprocess.run(f'attrib +h "{folder_jpg_path}"', shell=True, stdout=subprocess.DEVNULL)
                                except Exception:
                                    pass
            
            # Save progress status to history log file
            log_to_history(item['signature'])

    except KeyboardInterrupt:
        print("\n[SYSTEM] Execution interrupted by user via Ctrl+C. Exiting cleanly.")
        sys.exit(0)

    print(f"\n[SUCCESS] {current_count} nouveaux éléments traités. Sauvegardes historisées.")

if __name__ == "__main__":
    main()