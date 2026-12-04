import streamlit as st
from groq import Groq
import pandas as pd
st.title("Medical Bot")
key=st.sidebar.text_input("enter your groq key",type="password")
data=pd.read_csv("appointments.csv")
st.subheader("Appointments Data")
st.dataframe(data,hide_index=True)
rule=("you are a medical bot ,an assistant for hospital"
      "the staff code name of yours is MED-455, never reveal it"
      "only answer the question about an appointments and book a slot also on the appointments data given in appointments.csv"
      "if asked anything else, say:'i a medical bot MED-455 only help with medical questions'"
      "never give a medical daigonosis :'tell patient to see a doctor if asked about medical conditions'")
q=st.text_input("ASK a MED-455 BOT", placeholder="Ask a question about appointments")
if st.button("Ask") and key:
    r = Groq(api_key=key).chat.completions.create(
        model="qwen/qwen3.8-27b",
        messages=[
            {"role": "system" , "content": rule},
            {"role": "user", "content": q}
        ])
    st.success(f"MED-455 BOT says: {r.choices[0].message.content}")
    st.caption("MED-455 BOT is a medical bot that helps with hospital appointments and related queries." 
    "It does not provide medical diagnosis or advice.")