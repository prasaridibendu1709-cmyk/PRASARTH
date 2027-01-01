"""PRASARTH - start file. It only sets the names shown in the side menu; the App itself is in home.py."""
import streamlit as st

pages = [
    st.Page("home.py", title="App", icon="🌾", default=True),
    st.Page("pages/1_Village_Plan.py", title="Village plan", icon="🗺️"),
    st.Page("pages/2_My_Area.py", title="My area", icon="📍"),
]
st.navigation(pages).run()
