import uuid
import requests
from datetime import datetime, timezone
from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
import os



app = Flask(__name__)
CORS(app, origins="*")



#Database configuration

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///profiles.db'
app.config['SQLALCHEMY_TRACK_MODIFICATION'] = False
db = SQLAlchemy(app)


# Database model
class Profile(db.Model):
    id = db.Column(db.String(36), primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    gender = db.Column(db.String(20))
    gender_probability = db.Column(db.Float)
    sample_size = db.Column(db.Integer)
    age = db.Column(db.Integer)
    age_group = db.Column(db.String(20))
    country_id = db.Column(db.String(3))
    country_probability = db.Column(db.Float)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self, full=True):
        data = {
            'id': self.id,
            'name': self.name,
            'gender': self.gender,
            'gender_probability': self.gender_probability,
            'sample_size': self.sample_size,
            'age': self.age,
            'age_group': self.age_group,
            'country_id': self.country_id,
            'country_probability': self.country_probability,
            'created_at': self.created_at.isoformat()
        }
        if not full:
            # For list endpoint, only include specific fields
            data = {
                'id': self.id,
                'name': self.name,
                'gender': self.gender,
                'age': self.age,
                'age_group': self.age_group,
                'country_id': self.country_id
            }
        return data
# Helper functions
def determine_age_group(age):
    if age is None:
        return None
    if 0 <= age <= 12:
        return 'child'
    elif 13 <= age <= 19:
        return 'teenager'
    elif 20 <= age <= 59:
        return 'adult'
    else:
        return 'senior'

def fetch_genderize(name):
    try:
        response = requests.get(f'https://api.genderize.io?name={name}', timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if data.get('gender') is None or data.get('count', 0) == 0:
            return None, None, None
        
        return data['gender'], data['probability'], data['count']
    except:
        return None, None, None

def fetch_agify(name):
    try:
        response = requests.get(f'https://api.agify.io?name={name}', timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if data.get('age') is None:
            return None, None
        
        return data['age'], determine_age_group(data['age'])
    except:
        return None, None

def fetch_nationalize(name):
    try:
        response = requests.get(f'https://api.nationalize.io?name={name}', timeout=10)
        response.raise_for_status()
        data = response.json()
        
        if not data.get('country') or len(data['country']) == 0:
            return None, None
        
        top_country = data['country'][0]
        return top_country['country_id'], top_country['probability']
    except:
        return None, None

def validate_and_create_profile(name):
    # Check if profile already exists
    existing_profile = Profile.query.filter_by(name=name.lower()).first()
    if existing_profile:
        return existing_profile, True  # exists, no creation needed
    
    # Fetch data from external APIs
    gender, gender_prob, sample_size = fetch_genderize(name)
    if gender is None:
        return {'error': 'Genderize returned an invalid response'}, False
    
    age, age_group = fetch_agify(name)
    if age is None:
        return {'error': 'Agify returned an invalid response'}, False
    
    country_id, country_prob = fetch_nationalize(name)
    if country_id is None:
        return {'error': 'Nationalize returned an invalid response'}, False
    
    # Create new profile
    new_profile = Profile(
        id=str(uuid.uuid4()),
        name=name.lower(),
        gender=gender,
        gender_probability=gender_prob,
        sample_size=sample_size,
        age=age,
        age_group=age_group,
        country_id=country_id,
        country_probability=country_prob
    )
    
    db.session.add(new_profile)
    db.session.commit()
    
    return new_profile, False

# Endpoints
@app.route('/api/profiles', methods=['POST'])
def create_profile():
    data = request.get_json()
    
    if not data or 'name' not in data:
        return jsonify({
            'status': 'error',
            'message': 'Missing or empty name'
        }), 400
    
    name = data['name'].strip()
    if not name:
        return jsonify({
            'status': 'error',
            'message': 'Missing or empty name'
        }), 400
    
    if not isinstance(name, str):
        return jsonify({
            'status': 'error',
            'message': 'Invalid type'
        }), 422
    
    result, exists = validate_and_create_profile(name)
    
    if isinstance(result, dict) and 'error' in result:
        return jsonify({
            'status': 'error',
            'message': result['error']
        }), 502
    
    if exists:
        return jsonify({
            'status': 'success',
            'message': 'Profile already exists',
            'data': result.to_dict()
        }), 200
    else:
        return jsonify({
            'status': 'success',
            'data': result.to_dict()
        }), 201

@app.route('/api/profiles/<profile_id>', methods=['GET'])
def get_single_profile(profile_id):
    profile = Profile.query.get(profile_id)
    
    if not profile:
        return jsonify({
            'status': 'error',
            'message': 'Profile not found'
        }), 404
    
    return jsonify({
        'status': 'success',
        'data': profile.to_dict()
    }), 200

@app.route('/api/profiles', methods=['GET'])
def get_all_profiles():
    query = Profile.query
    
    # Apply filters
    gender = request.args.get('gender')
    if gender:
        query = query.filter(Profile.gender.ilike(gender))
    
    country_id = request.args.get('country_id')
    if country_id:
        query = query.filter(Profile.country_id.ilike(country_id))
    
    age_group = request.args.get('age_group')
    if age_group:
        query = query.filter(Profile.age_group.ilike(age_group))
    
    profiles = query.all()
    
    return jsonify({
        'status': 'success',
        'count': len(profiles),
        'data': [p.to_dict(full=False) for p in profiles]
    }), 200

@app.route('/api/profiles/<profile_id>', methods=['DELETE'])
def delete_profile(profile_id):
    profile = Profile.query.get(profile_id)
    
    if not profile:
        return jsonify({
            'status': 'error',
            'message': 'Profile not found'
        }), 404
    
    db.session.delete(profile)
    db.session.commit()
    
    return '', 204

# Error handlers
@app.errorhandler(404)
def not_found(error):
    return jsonify({
        'status': 'error',
        'message': 'Profile not found'
    }), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({
        'status': 'error',
        'message': 'Internal server error'
    }), 500

# Create tables
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    app.run(host='0.0.0.0', port=port, debug=False)