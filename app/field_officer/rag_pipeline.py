
# app/field_officer/rag_pipeline.py 

import os
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings  

def create_vector_db():

    CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
    
    file_path = os.path.join(CURRENT_DIR, "data", "guide.txt")

    print(f"📄 Loading file: {file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        text = f.read()

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=500,
        chunk_overlap=100
    )

    docs = splitter.create_documents([text])

    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )

    db = FAISS.from_documents(docs, embeddings)

    db.save_local(os.path.join(CURRENT_DIR, "guide_vector_db"))

    print("✅ Vector DB created successfully")


if __name__ == "__main__":
    create_vector_db()