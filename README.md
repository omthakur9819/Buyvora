# Buyvora 🛒

Buyvora is a modern e-commerce web application built with **Flask** and **PostgreSQL**. It features a clean user interface, product filtering, user authentication, and an administrative dashboard for inventory management.

## ✨ Features

- **User Authentication**: Secure signup and login system.
- **Product Management**: Browse, search, and filter products by category.
- **Shopping Cart**: Dynamic cart management for users.
- **Admin Dashboard**: Specialized tools for administrators to manage products and view orders.
- **Responsive Design**: Optimized for both desktop and mobile viewing with custom CSS.
- **PostgreSQL Database**: Robust data storage for products, users, and orders.

## 🚀 Tech Stack

- **Backend**: Python, Flask
- **Database**: PostgreSQL
- **Frontend**: HTML5, CSS3, JavaScript
- **Icons/Styling**: Font Awesome, Custom CSS Transitions

## 🛠️ Installation & Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/omthakur9819/Buyvora.git
   cd Buyvora
   ```

2. **Set up a virtual environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Environment Variables**:
   Create a `.env` file in the root directory and add your database configuration:
   ```env
   DB_NAME=your_db_name
   DB_USER=your_db_user
   DB_PASSWORD=your_db_password
   DB_HOST=localhost
   DB_PORT=5432
   SECRET_KEY=your_secret_key
   ```

5. **Initialize Database**:
   Import the `schema.sql` into your PostgreSQL database.

6. **Run the application**:
   ```bash
   python app.py
   ```

## 📸 Preview
<img width="1846" height="881" alt="image" src="https://github.com/user-attachments/assets/61451818-982a-4a52-8eb1-ae5c212fe624" />
<img width="1850" height="873" alt="image" src="https://github.com/user-attachments/assets/14b645f1-9c01-4c41-a1b6-e87a460d8913" />
<img width="1642" height="765" alt="image" src="https://github.com/user-attachments/assets/048145c0-41aa-40d5-bbab-e3ac82122245" />
<img width="1850" height="882" alt="image" src="https://github.com/user-attachments/assets/4afb231e-79ad-449b-b7a1-7e0b55aaf9b9" />

