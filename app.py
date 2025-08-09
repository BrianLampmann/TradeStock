from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, UserMixin, current_user
from werkzeug.security import generate_password_hash, check_password_hash

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io
import base64
import yfinance as yf

app = Flask(__name__)
app.secret_key = '123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///tradestockv3.db'

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'


class User(db.Model, UserMixin):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100))
    email = db.Column(db.String(150), unique=True, nullable=False)
    senha = db.Column(db.String(200), nullable=False)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


@app.route('/')
@app.route('/index', methods=['GET', 'POST'])
@login_required
def index():
    img = None
    resultado = None

    if request.method == 'POST':
        ticker_input = request.form['ticker'].strip().upper()
        ticker = ticker_input if ticker_input.endswith('.SA') else f"{ticker_input}.SA"

        dados = yf.download(ticker, period='30d', interval='1d')

        if not dados.empty and 'Close' in dados.columns:
            dados['EMA10'] = dados['Close'].ewm(span=10, adjust=False).mean()
            preco_atual = float(dados["Close"].iloc[-1]) if not dados.empty else 0.0
            ema10 = float(dados.iloc[-1]['EMA10'])

            status = "Tendência de alta – possível momento de VENDA" if preco_atual > ema10 else "Tendência de baixa – possível momento de COMPRA"

            resultado = {
                'ticker': ticker.upper(),
                'preco': round(preco_atual, 2),
                'ema': round(ema10, 2),
                'status': status
            }

            plt.figure(figsize=(10, 4))
            plt.plot(dados.index, dados['Close'], label='Preço Close', color='white')
            plt.plot(dados.index, dados['EMA10'], label='EMA10', color='lime')
            plt.title(f'{ticker} - Preço e Média 10 dias', color='white')
            plt.xlabel('Data', color='white')
            plt.ylabel('Preço (R$)', color='white')
            plt.grid(True, linestyle='--', alpha=0.5)
            plt.legend()
            plt.gca().set_facecolor('#121212')
            plt.gcf().set_facecolor('#121212')
            plt.tick_params(colors='white')
            plt.xticks(rotation=45)
            plt.tight_layout()

            buf = io.BytesIO()
            plt.savefig(buf, format='png', transparent=True)
            buf.seek(0)
            img = base64.b64encode(buf.read()).decode('utf-8')
            plt.close()
        else:
            resultado = {'erro': 'Ticker inválido ou sem dados disponíveis.'}

    return render_template('index.html', nome=current_user.nome, resultado=resultado, grafico=img)

class Ativo(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    codigo_acao = db.Column(db.String(10), nullable=False)
    quantidade = db.Column(db.Integer, nullable=False)
    preco_compra = db.Column(db.Float, nullable=False)
    data_compra = db.Column(db.String(10), nullable=False)

    usuario = db.relationship('User', backref=db.backref('ativos', lazy=True))



@app.route('/cadastro', methods=['GET', 'POST'])
def cadastro():
    if request.method == 'POST':
        nome = request.form['nome']
        email = request.form['email']
        senha = generate_password_hash(request.form['senha'])

        if User.query.filter_by(email=email).first():
            flash("E-mail já cadastrado.")
            return redirect(url_for('cadastro'))

        novo_usuario = User(nome=nome, email=email, senha=senha)
        db.session.add(novo_usuario)
        db.session.commit()
        flash("Cadastro realizado com sucesso.")
        return redirect(url_for('login'))

    return render_template('cadastro.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        senha = request.form['senha']
        user = User.query.filter_by(email=email).first()
        if user and check_password_hash(user.senha, senha):
            login_user(user)
            return redirect(url_for('index'))
        else:
            flash("E-mail ou senha inválidos.")
            return redirect(url_for('login'))
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))

@app.route("/minha-carteira")
@login_required
def minha_carteira():
    carteira = Ativo.query.filter_by(usuario_id=current_user.id).all()
    return render_template("minha_carteira.html", carteira=carteira)


@app.route("/adicionar-ativo", methods=["GET", "POST"])
@login_required
def adicionar_ativo():
    if request.method == "POST":
        codigo = request.form['codigo'].upper().strip()
        quantidade = int(request.form['quantidade'])
        preco = float(request.form['preco'])
        data = request.form['data']

        novo_ativo = Ativo(
            usuario_id=current_user.id,
            codigo_acao=codigo,
            quantidade=quantidade,
            preco_compra=preco,
            data_compra=data
        )
        db.session.add(novo_ativo)
        db.session.commit()
        flash("Ativo adicionado com sucesso!")
        return redirect(url_for("minha_carteira"))

    return render_template("adicionar_ativo.html")
# --- dashboard() ---
@app.route('/dashboard')
def dashboard():
    ativos = Ativo.query.filter_by(usuario_id=current_user.id).all()

    saldo_total = 0.0
    total_investido = 0.0
    detalhes = []
    nomes_ativos = []
    valores_atuais = []

    for ativo in ativos:
        ticker = ativo.codigo_acao.strip().upper()
        ticker_completo = f"{ticker}.SA" if not ticker.endswith(".SA") else ticker

        try:
            dados = yf.download(ticker_completo, period="1d", interval="1d")
            preco_atual = round(float(dados["Close"].iloc[-1]), 2) if not dados.empty else 0.0
        except Exception:
            preco_atual = 0.0

        valor_total_ativo = ativo.quantidade * preco_atual
        valor_investido = ativo.quantidade * ativo.preco_compra
        lucro = round(valor_total_ativo - valor_investido, 2)

        saldo_total += valor_total_ativo
        total_investido += valor_investido

        nomes_ativos.append(ticker)
        valores_atuais.append(round(valor_total_ativo, 2))

        detalhes.append({
            "codigo": ticker,
            "quantidade": ativo.quantidade,
            "preco_compra": ativo.preco_compra,
            "preco_atual": preco_atual,
            "valor_total": round(valor_total_ativo, 2),
            "lucro": lucro
        })

    lucro_prejuizo = round(saldo_total - total_investido, 2)

    return render_template(
        "dashboard.html",
        saldo_total=saldo_total,
        total_investido=total_investido,
        lucro_prejuizo=lucro_prejuizo,
        detalhes=detalhes,
        nomes_ativos=nomes_ativos,
        valores_atuais=valores_atuais
    )

@app.route("/editar-ativo/<int:id>", methods=["GET", "POST"])
@login_required
def editar_ativo(id):
    ativo = Ativo.query.get_or_404(id)

    # Garantir que o ativo pertence ao usuário logado
    if ativo.usuario_id != current_user.id:
        flash("Você não tem permissão para editar este ativo.")
        return redirect(url_for("minha_carteira"))

    if request.method == "POST":
        ativo.codigo_acao = request.form["codigo"].upper().strip()
        ativo.quantidade = int(request.form["quantidade"])
        ativo.preco_compra = float(request.form["preco"])
        ativo.data_compra = request.form["data"]

        db.session.commit()
        flash("Ativo atualizado com sucesso!")
        return redirect(url_for("minha_carteira"))

    return render_template("editar_ativo.html", ativo=ativo)


@app.route("/excluir-ativo/<int:id>")
@login_required
def excluir_ativo(id):
    ativo = Ativo.query.get_or_404(id)

    # Garantir que o ativo pertence ao usuário logado
    if ativo.usuario_id != current_user.id:
        flash("Você não tem permissão para excluir este ativo.")
        return redirect(url_for("minha_carteira"))

    db.session.delete(ativo)
    db.session.commit()
    flash("Ativo excluído com sucesso!")
    return redirect(url_for("minha_carteira"))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)
