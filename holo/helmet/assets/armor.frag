#version 130
uniform int finish;
uniform float assembly;
uniform float eyeLight;
uniform vec4 feedPlane;
uniform vec4 feedSphere;
uniform sampler2D room;
uniform sampler2D finishResponse;
uniform sampler2D faceGrain;
uniform float chromeLens;
in vec2 metalUV;
in vec3 eyePos;
in vec3 eyeNormal;
in vec3 localPos;
out vec4 color;

// Smooth extended sources, evaluated on the reflection vector in camera space.
float stripLight(vec3 r, vec3 axis, vec2 spread) {
    axis = normalize(axis);
    vec3 tangent = normalize(cross(vec3(0,1,0), axis));
    vec2 d = vec2(dot(r,tangent), dot(r,cross(axis,tangent))) / spread;
    return exp(-dot(d,d)) * smoothstep(.08,.72,dot(r,axis));
}

float hairline(float frequency) {
    float u = metalUV.y*2.025*frequency + .48*sin(13.*metalUV.x+localPos.y);
    float a = floor(u), t = fract(u);
    float left = fract(sin(a*37.13)*4567.21);
    float right = fract(sin((a+1.)*37.13)*4567.21);
    return (mix(left,right,t*t*(3.-2.*t))-.5)*(1.-smoothstep(.3,1.2,fwidth(u)));
}

void main() {
    if (dot(localPos,feedPlane.xyz) > feedPlane.w) discard;
    vec3 hinge = localPos-feedSphere.xyz;
    if (feedSphere.w >= 0. && dot(hinge,hinge) > feedSphere.w*feedSphere.w) discard;
    float side = abs(localPos.x);
    if (finish == 0 && assembly < 1.) {
        // Flexible backing follows the ear carriers. Across the human face it
        // closes underneath the chin carriage and the falling brow.
        float azimuth = atan(side, -localPos.y);
        float around = smoothstep(.38,1.65,azimuth);
        float arrival = mix(.852,.18,around) + .035*max(0.,localPos.x);
        arrival -= .22*smoothstep(.30,.92,abs(localPos.z));
        arrival += .035*localPos.z*around;
        if (assembly < arrival) discard;
    }
    vec3 n = normalize(eyeNormal);
    vec3 v = normalize(-eyePos);
    vec3 r = reflect(-v,n);
    float edge = pow(1.-max(0.,dot(n,v)), 3.);
    float light = smoothstep(-.65,.91,dot(n,normalize(vec3(-.45,.76,.58))));
    float ignition = smoothstep(.0,.63,eyeLight-.34*(1.-smoothstep(.14,.53,side)));
    if (finish == 5 || finish == 6) {
        vec3 glass = vec3(.038,.083,.102) + vec3(.08,.12,.13)*light;
        vec3 emission = finish == 6 ? mix(vec3(.90,.98,1.),vec3(.83,.985,1.),chromeLens)
                                    : mix(vec3(.38,.76,.92),vec3(.05,.77,1.),chromeLens);
        color = vec4(mix(glass,emission,ignition),1.);
        return;
    }

    bool silver = finish == 3;
    bool chrome = finish == 4;
    // Sample each measured finish by view normal. Features in this lookup
    // move with the reflection; the tooling grain stays in the die's UV space.
    vec3 response = texture(finishResponse,.5+.497*n.xy).rgb;
    vec2 envUV = vec2(.5+atan(r.x,r.z)*.15915, .5+.5*r.y);
    vec3 reflected = texture(room,envUV).rgb;
    float ambient = dot(reflected,vec3(.2126,.7152,.0722));
    float key = stripLight(r,vec3(-.56,.52,.65),vec2(.145,.53));
    float rim = stripLight(r,vec3(.90,.24,.32),vec2(.085,.66));
    vec3 result;
    if (silver || chrome) {
        float tooling = (texture(faceGrain,metalUV).r-.502)*.36;
        float brush = .45*hairline(109.)+.35*hairline(233.)+.20*hairline(465.);
        float strip = stripLight(r,vec3(.90,-.12,-.40),vec2(.065,.87));
        float glint = stripLight(r,vec3(-.44,.51,.74),vec2(.13,.35));
        float finishTone = silver ? .97*response.r+.047*key+.045*rim
                                  : .84*response.g+.17*key+.17*rim+.23*strip+.46*glint*glint;
        float roomBounce = (ambient-.48)*(silver ? .040 : .035);
        result = vec3(finishTone+roomBounce+tooling+(silver ? .042 : .006)*brush);
        result += (reflected-ambient)*(silver ? .014 : .012);
    } else {
        float coating = finish == 1 ? 1. : (finish == 2 ? 1.12 : .66);
        float satin = stripLight(r,vec3(-.31,.83,.45),vec2(.48,.23));
        result = vec3(response.b*coating + .020*edge + .025*rim + .065*satin) * vec3(.98,.99,1.015);
    }
    float lensZ = -.018+.072*(side-.31);
    float nearLens = smoothstep(.13,.23,side)*(1.-smoothstep(.44,.55,side))
                   * exp(-46.*abs(localPos.z-lensZ))*smoothstep(.48,.68,-localPos.y);
    result += vec3(.008,.083,.108)*nearLens*ignition;
    color = vec4(clamp(result,0.,1.),1.);
}
