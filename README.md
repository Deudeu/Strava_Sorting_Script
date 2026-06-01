# Strava_Sorting_Script
If you want to regain control of your data, here's a script that sorts Strava offline data.

it will : 

-parse activities, 
-create windows folders per activity : YYYY-MM-DD - ReverseGeocodedLocation - ActivityName
-store picture of the activity in YYYY-MM-DD - activityName 00x.jpg
-store a picture of the activity GPS trace (openstreetmap)
-create a text file with activity name, comment, location
-create folder.jpg & icon
-save progress to a text file (to update only what's necessary)






1st step: retrieve Strava data : 
1. Bulk Archive (All Activities & Profile Data)Download a .zip file containing all your activities (as CSVs), photos, routes, and posts.
     Go to Strava and log into your account.
     Hover over your profile icon in the top right corner and select Settings.
     Under the My Account tab, scroll to Download or Delete Your Account and click Get Started.
     Select Request your archive. 
     You will receive an email with the download link shortly.


2. Install Python & dependencies :
pip install pandas gpxpy staticmap Pillow fitparse reverse_geocoder

3. Usage: python script_name.py
